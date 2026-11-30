"""API REST de ShopFast: recomendaciones y captura de interacciones."""

import logging
import os
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from threading import Lock
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from pydantic import BaseModel, Field, model_validator

from src.api.event_queue import EventPublisher
from src.model.recommender import RecommenderService

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

app = FastAPI(
    title="ShopFast Recommendations API",
    description="Recomendaciones personalizadas de productos tecnológicos con SVD.",
    version="1.0.0",
)

_recommender = None
_event_publisher = EventPublisher()
_request_times: dict[str, deque] = defaultdict(deque)
_rate_lock = Lock()


class InteractionEvent(BaseModel):
    """Evento de clic, compra o valoración comunicado por un cliente."""

    user_id: str = Field(min_length=1, max_length=64)
    product_id: str = Field(min_length=1, max_length=64)
    interaction_type: Literal["clic", "compra", "rating"]
    rating: float | None = Field(default=None, ge=1.0, le=5.0)

    @model_validator(mode="after")
    def rating_required_for_rating_event(self):
        if self.interaction_type == "rating" and self.rating is None:
            raise ValueError("El evento rating requiere una valoración entre 1 y 5.")
        return self


def get_recommender():
    global _recommender
    if _recommender is None:
        _recommender = RecommenderService()
    return _recommender


def require_api_access(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="x-api-key"),
) -> None:
    expected_key = os.getenv("API_KEY", "dev-shopfast-key")
    if not x_api_key or not secrets.compare_digest(x_api_key, expected_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key faltante o inválida.",
        )

    limit = max(1, int(os.getenv("RATE_LIMIT_REQUESTS", "120")))
    window = max(1, int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60")))
    client_id = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with _rate_lock:
        requests = _request_times[client_id]
        while requests and now - requests[0] >= window:
            requests.popleft()
        if len(requests) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Límite de solicitudes excedido; inténtalo más tarde.",
                headers={"Retry-After": str(window)},
            )
        requests.append(now)


@app.get("/health", tags=["estado"])
def health():
    """Comprueba disponibilidad básica del proceso."""
    return {"status": "ok", "service": "shopfast-recommendations"}


@app.get("/recommendations/{user_id}", tags=["recomendaciones"])
def recommendations(
    user_id: str,
    _: None = Depends(require_api_access),
):
    """Retorna hasta diez productos, con fallback a los más vendidos."""
    try:
        items = get_recommender().recommend(user_id, limit=10)
    except Exception as exc:
        logger.exception("Error generando recomendaciones para %s.", user_id)
        try:
            items = RecommenderService().recommend(user_id, limit=10)
        except Exception as fallback_exc:
            logger.exception("También falló el mecanismo de fallback.")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="No fue posible generar recomendaciones.",
            ) from fallback_exc
        if not items:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="No fue posible generar recomendaciones.",
            ) from exc
    return {"user_id": user_id, "recommendations": items}


@app.post(
    "/track-interaction",
    status_code=status.HTTP_202_ACCEPTED,
    tags=["interacciones"],
)
def track_interaction(
    event: InteractionEvent,
    _: None = Depends(require_api_access),
):
    """Valida y publica un evento de interacción."""
    payload = event.model_dump()
    payload["timestamp"] = datetime.now(timezone.utc).isoformat()
    try:
        _event_publisher.publish(payload)
    except Exception as exc:
        logger.exception("No se pudo conservar el evento de interacción.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No fue posible registrar la interacción.",
        ) from exc
    return {"status": "accepted", "message": "Interacción registrada."}
