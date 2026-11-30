# ShopFast: recomendaciones de productos tecnológicos

Proyecto de la Evaluación Parcial 3 (EP3) de ITY1102. Entrena un recomendador SVD con interacciones usuario-producto, expone recomendaciones mediante FastAPI y permite explorarlas e informar eventos desde Streamlit.

## Requisitos

- Python 3.11
- pip
- Docker Desktop (opcional, para ejecutar API y dashboard juntos)

En Windows, `scikit-surprise` compila extensiones nativas: antes de instalar
las dependencias se necesita Visual Studio Build Tools 2022 con la carga
**Desarrollo para el escritorio con C++**. En Linux/macOS se requiere un
compilador C/C++ disponible. La imagen Docker instala `build-essential`.

## Instalación y entrenamiento local

Desde PowerShell, en la raíz del repositorio:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m src.model.train
```

Si no existe `data/shopfast_interactions.csv`, el entrenamiento invoca el generador y crea un conjunto reproducible con 300 usuarios, 80 productos y más de 5.000 interacciones. El modelo, catálogo, productos más vendidos y métricas se guardan en `models/model.pkl`. Para regenerar los datos explícitamente:

```powershell
python -m src.model.generate_dataset
```

El entrenamiento imprime RMSE, Precision@10, Recall@10 y F1-Score@10. Las métricas top-k consideran relevantes las interacciones de prueba con rating >= 4.

## Ejecutar API y dashboard

Terminal 1 (API):

```powershell
$env:API_KEY = "dev-shopfast-key"
python -m uvicorn src.api.main:app --reload
```

Terminal 2 (dashboard):

```powershell
$env:API_URL = "http://localhost:8000"
$env:API_KEY = "dev-shopfast-key"
python -m streamlit run src/dashboard/app.py
```

La API queda en `http://localhost:8000`, Swagger en `/docs`, y el dashboard en `http://localhost:8501`. `/health` es público; las rutas de recomendaciones e interacciones requieren la cabecera `x-api-key`. El límite básico predeterminado es 120 solicitudes por minuto por cliente y se puede ajustar con `RATE_LIMIT_REQUESTS` y `RATE_LIMIT_WINDOW_SECONDS`.

Ejemplo PowerShell:

```powershell
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod -Headers @{ "x-api-key" = "dev-shopfast-key" } `
  http://localhost:8000/recommendations/U-001
Invoke-RestMethod -Method Post -ContentType "application/json" `
  -Headers @{ "x-api-key" = "dev-shopfast-key" } `
  -Body '{"user_id":"U-001","product_id":"P-001","interaction_type":"clic"}' `
  http://localhost:8000/track-interaction
```

Las interacciones se guardan en `data/events.jsonl` por defecto. Se puede seleccionar `EVENT_QUEUE=memory`, `EVENT_QUEUE=file`, `EVENT_QUEUE=sqs` (requiere `AWS_SQS_QUEUE_URL`) o `EVENT_QUEUE=rabbitmq` (requiere `RABBITMQ_URL`). Si SQS/RabbitMQ no está disponible, se registra el problema y se conserva el evento en el archivo local.

## Pruebas y carga

```powershell
python -m pytest -q
```

Con la API levantada, ejecutar una prueba de carga básica:

```powershell
python -m locust -f tests/locustfile.py --host http://localhost:8000
```

Abrir `http://localhost:8089`; configurar `API_KEY` en el entorno del proceso que ejecuta Locust. Para modo headless:

```powershell
$env:API_KEY = "dev-shopfast-key"
python -m locust -f tests/locustfile.py --host http://localhost:8000 `
  --users 10 --spawn-rate 2 --run-time 1m --headless
```

## Docker Compose

Entrenar el modelo primero para persistirlo localmente y luego ejecutar:

```powershell
python -m src.model.train
docker compose up --build
```

API: `http://localhost:8000`; dashboard: `http://localhost:8501`. Compose monta `models/` y `data/` para conservar modelo y eventos. Para detener: `Ctrl+C` y `docker compose down`.

## Despliegue en AWS

### S3 y SageMaker

1. Cree un bucket y cargue los datos (o el modelo) con AWS CLI:
   ```powershell
   aws s3 mb s3://<bucket-unico>
   aws s3 cp data/shopfast_interactions.csv s3://<bucket-unico>/shopfast/data/interactions.csv
   ```
2. Entrene localmente o desde un job de SageMaker con la misma versión de Python/dependencias. Para un entrenamiento reproducible local:
   ```powershell
   python -m src.model.train
   aws s3 cp models/model.pkl s3://<bucket-unico>/shopfast/models/model.pkl
   ```
3. Para inferencia administrada, despliegue un endpoint SageMaker que acepte JSON `{"user_id":"U-001","limit":10}` y responda una lista (o `{"predictions":[...]}`) con `product_id` y `predicted_score` o `score`. Asigne al rol de ejecución de la API permisos `sagemaker:InvokeEndpoint` y configure:
   ```text
   SAGEMAKER_ENDPOINT=<nombre-endpoint>
   AWS_REGION=<region>
   ```
   La API invoca SageMaker con `boto3`; si la llamada falla intenta el modelo local y finalmente usa los más vendidos. Si no configura endpoint, la inferencia es local desde `MODEL_PATH` (por defecto `models/model.pkl`).

### API en EC2

1. Cree una instancia EC2 con Python 3.11 o Docker y asigne un rol IAM mínimo para leer el artefacto S3 y, opcionalmente, invocar SageMaker o enviar a SQS.
2. Copie/descargue el artefacto y el proyecto; instale dependencias, configure `API_KEY` y `MODEL_PATH` y arranque con:
   ```bash
   python -m uvicorn src.api.main:app --host 0.0.0.0 --port 8000
   ```
   Alternativamente use `docker compose up --build -d`.
3. Restrinja el Security Group al tráfico necesario y coloque TLS/reverse proxy (por ejemplo, Nginx) delante de la API. No exponga la API key en repositorios ni en el dashboard público; use Secrets Manager/Parameter Store para secretos de producción.

La clave predeterminada `dev-shopfast-key` es solo para desarrollo. En AWS configure una clave segura con `API_KEY`; almacene el modelo fuera de Git y aplique permisos IAM de mínimo privilegio.

## Estructura

```text
src/
  api/          FastAPI, autenticación, limitación de solicitudes y publicación de eventos
  dashboard/    Interfaz Streamlit
  model/        Datos sintéticos, entrenamiento, evaluación e inferencia
tests/          Pruebas API y escenario Locust
data/           Dataset y eventos locales (generados)
models/         Artefacto del modelo (generado)
```
