"""Comprobaciones del generador de datos sintéticos."""

import pandas as pd

from src.model.generate_dataset import CATEGORIES, generate_dataset
from src.model.recommender import RecommenderService


def test_generated_dataset_meets_required_shape_and_is_reproducible(tmp_path):
    first = generate_dataset(tmp_path / "first.csv", seed=42)
    second = generate_dataset(tmp_path / "second.csv", seed=42)

    required_columns = {
        "user_id",
        "product_id",
        "product_name",
        "category",
        "price",
        "interaction_type",
        "rating",
    }
    assert len(first) >= 5_000
    assert first["user_id"].nunique() == 300
    assert first["product_id"].nunique() == 80
    assert required_columns <= set(first.columns)
    assert set(first["category"]) == set(CATEGORIES)
    assert first["rating"].between(1.0, 5.0).all()
    pd.testing.assert_frame_equal(first, second)


def test_missing_model_uses_product_catalog_fallback(tmp_path):
    service = RecommenderService(model_path=tmp_path / "missing.pkl")

    recommendations = service.recommend("U-999", limit=10)

    assert len(recommendations) == 10
    assert all(item["product_id"].startswith("P-") for item in recommendations)
    assert all("más vendidos" in item["reason"] for item in recommendations)
