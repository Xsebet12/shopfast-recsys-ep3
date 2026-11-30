"""Pruebas funcionales de contrato, seguridad y fallback de la API."""

import pytest
from fastapi.testclient import TestClient

from src.api import main


class FakeRecommender:
    def recommend(self, user_id: str, limit: int = 10):
        fallback = user_id == "U-999"
        return [
            {
                "product_id": f"P-{number:03d}",
                "name": f"Producto {number}",
                "category": "Audio",
                "predicted_score": 4.9 - number / 100,
                "reason": (
                    "Producto popular entre los más vendidos."
                    if fallback
                    else "Afinidad con Audio según tus interacciones."
                ),
            }
            for number in range(1, min(limit, 10) + 1)
        ]


class FakePublisher:
    def __init__(self):
        self.events = []

    def publish(self, event):
        self.events.append(event)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("API_KEY", "test-secret")
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "120")
    monkeypatch.setattr(main, "_recommender", FakeRecommender())
    publisher = FakePublisher()
    monkeypatch.setattr(main, "_event_publisher", publisher)
    main._request_times.clear()
    return TestClient(main.app), publisher


def auth_headers():
    return {"x-api-key": "test-secret"}


def test_health_is_public(client):
    response = client[0].get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_recommendations_return_top_ten_with_required_fields(client):
    response = client[0].get("/recommendations/U-001", headers=auth_headers())
    assert response.status_code == 200
    recommendations = response.json()["recommendations"]
    assert len(recommendations) == 10
    assert {"product_id", "name", "category", "predicted_score", "reason"} <= set(
        recommendations[0]
    )


def test_recommendations_are_sorted_by_score(client):
    response = client[0].get("/recommendations/U-001", headers=auth_headers())
    scores = [item["predicted_score"] for item in response.json()["recommendations"]]
    assert scores == sorted(scores, reverse=True)


def test_unknown_user_uses_seller_fallback(client):
    response = client[0].get("/recommendations/U-999", headers=auth_headers())
    assert response.status_code == 200
    assert "popular" in response.json()["recommendations"][0]["reason"]


def test_recommendations_require_api_key(client):
    response = client[0].get("/recommendations/U-001")
    assert response.status_code == 401


def test_invalid_api_key_is_rejected(client):
    response = client[0].get(
        "/recommendations/U-001", headers={"x-api-key": "wrong"}
    )
    assert response.status_code == 401


def test_tracking_returns_202_and_persists_event(client):
    response = client[0].post(
        "/track-interaction",
        headers=auth_headers(),
        json={
            "user_id": "U-001",
            "product_id": "P-001",
            "interaction_type": "clic",
        },
    )
    assert response.status_code == 202
    assert len(client[1].events) == 1
    assert client[1].events[0]["user_id"] == "U-001"
    assert "timestamp" in client[1].events[0]


def test_tracking_requires_api_key(client):
    response = client[0].post(
        "/track-interaction",
        json={
            "user_id": "U-001",
            "product_id": "P-001",
            "interaction_type": "clic",
        },
    )
    assert response.status_code == 401


def test_invalid_interaction_type_is_rejected(client):
    response = client[0].post(
        "/track-interaction",
        headers=auth_headers(),
        json={
            "user_id": "U-001",
            "product_id": "P-001",
            "interaction_type": "vista",
        },
    )
    assert response.status_code == 422


def test_rating_event_requires_rating(client):
    response = client[0].post(
        "/track-interaction",
        headers=auth_headers(),
        json={
            "user_id": "U-001",
            "product_id": "P-001",
            "interaction_type": "rating",
        },
    )
    assert response.status_code == 422


def test_rating_out_of_range_is_rejected(client):
    response = client[0].post(
        "/track-interaction",
        headers=auth_headers(),
        json={
            "user_id": "U-001",
            "product_id": "P-001",
            "interaction_type": "rating",
            "rating": 5.5,
        },
    )
    assert response.status_code == 422


def test_malformed_payload_is_rejected(client):
    response = client[0].post(
        "/track-interaction",
        headers=auth_headers(),
        json={"user_id": "U-001"},
    )
    assert response.status_code == 422


def test_tracking_accepts_purchase_with_optional_rating(client):
    response = client[0].post(
        "/track-interaction",
        headers=auth_headers(),
        json={
            "user_id": "U-001",
            "product_id": "P-002",
            "interaction_type": "compra",
            "rating": 5,
        },
    )
    assert response.status_code == 202


def test_rate_limit_returns_429(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "1")
    response1 = client[0].get("/recommendations/U-001", headers=auth_headers())
    response2 = client[0].get("/recommendations/U-001", headers=auth_headers())
    assert response1.status_code == 200
    assert response2.status_code == 429
