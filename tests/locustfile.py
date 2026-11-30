"""Carga de recomendaciones y recepción de eventos de ShopFast."""

import os
import random

from locust import HttpUser, between, task


class ShopFastUser(HttpUser):
    wait_time = between(0.3, 1.2)

    def on_start(self):
        self.headers = {"x-api-key": os.getenv("API_KEY", "dev-shopfast-key")}
        self.user_id = f"U-{random.randint(1, 300):03d}"

    @task(4)
    def get_recommendations(self):
        self.client.get(
            f"/recommendations/{self.user_id}",
            headers=self.headers,
            name="/recommendations/[user_id]",
        )

    @task(1)
    def track_interaction(self):
        self.client.post(
            "/track-interaction",
            headers=self.headers,
            json={
                "user_id": self.user_id,
                "product_id": f"P-{random.randint(1, 80):03d}",
                "interaction_type": random.choice(["clic", "compra", "rating"]),
                "rating": 4.0,
            },
        )
