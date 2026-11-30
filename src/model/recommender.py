"""Carga del artefacto SVD e inferencia local o delegada a SageMaker."""

import json
import logging
import os
import pickle
from pathlib import Path

from src.model.generate_dataset import build_catalog

logger = logging.getLogger(__name__)
ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_PATH = ROOT_DIR / "models" / "model.pkl"


class RecommenderService:
    """Entrega recomendaciones y productos populares cuando no hay modelo útil."""

    def __init__(self, model_path: Path | None = None):
        self.model_path = Path(model_path or os.getenv("MODEL_PATH", DEFAULT_MODEL_PATH))
        self.model = None
        self.trainset = None
        self.catalog = {
            product["product_id"]: {
                "product_id": product["product_id"],
                "name": product["product_name"],
                "category": product["category"],
                "price": product["price"],
            }
            for product in build_catalog()
        }
        self.top_sellers = [product_id for product_id in self.catalog]
        if self.model_path.is_file():
            try:
                with self.model_path.open("rb") as file:
                    artifact = pickle.load(file)
                self.model = artifact["model"]
                self.trainset = artifact["trainset"]
                self.catalog.update(artifact["catalog"])
                self.top_sellers = artifact.get("top_sellers", self.top_sellers)
                self.metrics = artifact.get("metrics", {})
            except (OSError, EOFError, pickle.UnpicklingError, KeyError, TypeError):
                logger.exception(
                    "No se pudo cargar el artefacto %s; se usarán los más vendidos.",
                    self.model_path,
                )
                self.metrics = {}
        else:
            self.metrics = {}

        configured_sellers = os.getenv("TOP_SELLERS_FALLBACK")
        if configured_sellers:
            self.top_sellers = [
                product_id.strip()
                for product_id in configured_sellers.split(",")
                if product_id.strip() in self.catalog
            ] or self.top_sellers

    def _fallback(self, limit: int) -> list[dict]:
        recommendations = []
        for product_id in self.top_sellers:
            product = self.catalog.get(product_id)
            if product is None:
                continue
            recommendations.append(
                {
                    "product_id": product_id,
                    "name": product["name"],
                    "category": product["category"],
                    "predicted_score": 4.5,
                    "reason": "Producto popular entre los más vendidos de ShopFast.",
                }
            )
            if len(recommendations) == limit:
                break
        return recommendations

    def _is_known_user(self, user_id: str) -> bool:
        if self.trainset is None:
            return True
        try:
            self.trainset.to_inner_uid(user_id)
            return True
        except ValueError:
            return False

    def _local_recommendations(self, user_id: str, limit: int) -> list[dict]:
        if self.model is None or self.trainset is None or not self._is_known_user(user_id):
            return self._fallback(limit)

        inner_user = self.trainset.to_inner_uid(user_id)
        seen = {
            self.trainset.to_raw_iid(inner_id)
            for inner_id, _ in self.trainset.ur[inner_user]
        }
        category_scores = {}
        category_counts = {}
        for inner_item, rating in self.trainset.ur[inner_user]:
            product_id = self.trainset.to_raw_iid(inner_item)
            category = self.catalog.get(product_id, {}).get("category")
            if category:
                category_scores[category] = category_scores.get(category, 0.0) + rating
                category_counts[category] = category_counts.get(category, 0) + 1
        category_affinity = {
            category: score / category_counts[category]
            for category, score in category_scores.items()
        }

        predictions = []
        for product_id, product in self.catalog.items():
            if product_id in seen:
                continue
            score = float(self.model.predict(user_id, product_id).est)
            affinity = category_affinity.get(product["category"])
            reason = (
                f"Afinidad con {product['category']}: rating medio "
                f"{affinity:.1f}/5 en tus interacciones."
                if affinity is not None
                else f"Recomendado por patrones de usuarios con gustos similares en {product['category']}."
            )
            predictions.append(
                {
                    "product_id": product_id,
                    "name": product["name"],
                    "category": product["category"],
                    "predicted_score": round(score, 3),
                    "reason": reason,
                }
            )
        return sorted(
            predictions, key=lambda item: item["predicted_score"], reverse=True
        )[:limit]

    def _sagemaker_recommendations(self, user_id: str, limit: int) -> list[dict]:
        import boto3
        from botocore.config import Config

        endpoint = os.environ["SAGEMAKER_ENDPOINT"]
        client = boto3.client(
            "sagemaker-runtime",
            region_name=os.getenv("AWS_REGION"),
            config=Config(
                connect_timeout=3,
                read_timeout=5,
                retries={"max_attempts": 1},
            ),
        )
        response = client.invoke_endpoint(
            EndpointName=endpoint,
            ContentType="application/json",
            Accept="application/json",
            Body=json.dumps({"user_id": user_id, "limit": limit}),
        )
        payload = json.loads(response["Body"].read().decode("utf-8"))
        predictions = payload.get("predictions", payload) if isinstance(payload, dict) else payload
        if not isinstance(predictions, list):
            raise ValueError("La respuesta SageMaker debe contener una lista de predicciones.")
        results = []
        for item in predictions[:limit]:
            product_id = item["product_id"]
            product = self.catalog.get(product_id)
            if product is None:
                continue
            results.append(
                {
                    "product_id": product_id,
                    "name": item.get("name", product["name"]),
                    "category": item.get("category", product["category"]),
                    "predicted_score": float(
                        item.get("predicted_score", item.get("score"))
                    ),
                    "reason": item.get(
                        "reason",
                        "Predicción generada por el endpoint de SageMaker.",
                    ),
                }
            )
        return sorted(
            results, key=lambda item: item["predicted_score"], reverse=True
        )[:limit]

    def recommend(self, user_id: str, limit: int = 10) -> list[dict]:
        """Prioriza SageMaker si está configurado; conserva inferencia y fallback local."""
        if self.trainset is not None and not self._is_known_user(user_id):
            return self._fallback(limit)

        endpoint = os.getenv("SAGEMAKER_ENDPOINT")
        if endpoint:
            try:
                recommendations = self._sagemaker_recommendations(user_id, limit)
                if recommendations:
                    return recommendations
                logger.warning("SageMaker no devolvió productos para %s.", user_id)
            except Exception:
                logger.exception(
                    "Falló la inferencia de SageMaker; se usará la alternativa local."
                )
        if self.model is not None:
            return self._local_recommendations(user_id, limit)
        return self._fallback(limit)
