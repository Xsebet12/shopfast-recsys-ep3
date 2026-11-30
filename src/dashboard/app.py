"""Dashboard Streamlit para explorar recomendaciones y simular interacciones."""

import os

import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
API_KEY = os.getenv("API_KEY", "dev-shopfast-key")
HEADERS = {"x-api-key": API_KEY}

st.set_page_config(page_title="ShopFast | Recomendaciones", page_icon="🛒", layout="wide")
st.title("ShopFast · Recomendaciones de tecnología")
st.caption("Recomendaciones SVD, afinidad estimada y captura de interacciones.")

user_id = st.selectbox("Selecciona un usuario", [f"U-{number:03d}" for number in range(1, 301)])
if st.button("Consultar recomendaciones", type="primary"):
    try:
        response = requests.get(
            f"{API_URL}/recommendations/{user_id}", headers=HEADERS, timeout=8
        )
        response.raise_for_status()
        st.session_state["recommendations"] = response.json()["recommendations"]
        st.session_state["selected_user"] = user_id
    except requests.RequestException as exc:
        st.error(f"No fue posible consultar la API: {exc}")

recommendations = st.session_state.get("recommendations", [])
if recommendations:
    st.subheader(f"Top {len(recommendations)} para {st.session_state['selected_user']}")
    for rank, product in enumerate(recommendations, start=1):
        with st.container(border=True):
            left, right = st.columns([4, 1])
            left.markdown(f"**{rank}. {product['name']}** · {product['category']}")
            left.caption(product["reason"])
            right.metric("Afinidad", f"{product['predicted_score']:.2f} / 5")

    st.subheader("Simular interacción")
    selected_product = st.selectbox(
        "Producto", [item["product_id"] for item in recommendations]
    )
    interaction_type = st.selectbox("Tipo", ["clic", "compra", "rating"])
    rating = None
    if interaction_type == "rating":
        rating = st.slider("Valoración", min_value=1.0, max_value=5.0, value=4.0, step=0.5)
    if st.button("Enviar interacción"):
        payload = {
            "user_id": st.session_state["selected_user"],
            "product_id": selected_product,
            "interaction_type": interaction_type,
        }
        if rating is not None:
            payload["rating"] = rating
        try:
            response = requests.post(
                f"{API_URL}/track-interaction",
                headers=HEADERS,
                json=payload,
                timeout=8,
            )
            response.raise_for_status()
            st.success("Interacción aceptada por la API.")
        except requests.RequestException as exc:
            st.error(f"No fue posible registrar la interacción: {exc}")
else:
    st.info("Consulta un usuario para mostrar sus productos recomendados.")
