# ShopFast Recommender System — EP3

Repositorio del proyecto de despliegue y optimización del sistema de recomendaciones de ShopFast.

## Estado

La implementación final, el despliegue en AWS SageMaker y las evidencias de evaluación se incorporarán en esta entrega.

## Contenido previsto

- `api/`: API FastAPI y procesamiento de eventos.
- `model/`: entrenamiento e inferencia.
- `dashboard/`: interfaz Streamlit.
- `tests/`: pruebas funcionales y de carga.
- `Dockerfile` y `docker-compose.yml`: ejecución local en contenedores.
- `Docs/`: documentos y pautas del proyecto.

## Desarrollo

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest tests/
```
