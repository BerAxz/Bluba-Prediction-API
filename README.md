# BLUBA Predict API

Backend inicial CSV → PostgreSQL → FastAPI.

## Arranque local

Requiere Python 3.12+ y Docker.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'

docker compose up -d
alembic upgrade head
python -m app.cli import-data --dir ./data
uvicorn app.main:app --reload
```

Abrir: <http://localhost:8000/docs>

La activación de `.venv` es necesaria para que `alembic`, `python` y `uvicorn` usen las dependencias del proyecto. Alternativamente, usar `.venv/bin/alembic`, `.venv/bin/python` y `.venv/bin/uvicorn`.

## Endpoints

- `GET /health`
- `GET /cases`
- `GET /cases/{case_id}`
- `GET /cases/{case_id}/timeline`
- `GET /cases/{case_id}/features?cutoff=YYYY-MM-DD`

La importación es transaccional, valida columnas, fechas y referencias, y puede ejecutarse varias veces sin duplicar registros.

OpenAI es opcional. Con `OPENAI_ENABLED=false` se usan los extractores y templates locales. Al activarlo, se requiere `OPENAI_API_KEY` y `OPENAI_MODEL`; cualquier timeout, rate limit, error o JSON inválido vuelve automáticamente al fallback. No se envían IDs ni nombres de casos.

El endpoint de features construye un vector point-in-time inclusivo al `cutoff`; no usa registros posteriores y expone indicadores explícitos de missingness.

## Datos sintéticos

Los datos sintéticos son determinísticos y no modifican registros `REAL`:

```bash
python -m app.cli generate-synthetic --cases 200 --days 60 --seed 42
python -m app.cli clear-synthetic
```

Cada día sintético conserva `latent_risk_probability` únicamente para evaluar el simulador. Esta variable no forma parte de los features ni de las respuestas del endpoint de features.

## Modelo de riesgo

Entrenamiento de demo (por defecto se recomienda `SYNTHETIC`):

```bash
python -m app.cli train-model --source SYNTHETIC --seed 42
```

Esto genera `artifacts/model.joblib` y `artifacts/model_metadata.json`. Las métricas sobre datos sintéticos no representan validación clínica.

Predicción para un cutoff diario:

```bash
curl -X POST http://localhost:8000/cases/SYN-00001/predict \
  -H 'Content-Type: application/json' \
  -d '{"cutoff":"2026-01-05"}'
```

Explicación determinística de la última predicción:

```bash
curl http://localhost:8000/cases/SYN-00001/predictions/latest/explanation
```

Las contribuciones se calculan directamente como `coeficiente × valor one-hot`, se agrupan por variable conceptual y se guardan en `prediction_factors`. No se utiliza un LLM.

La explicación legible opcional está disponible en:

```text
GET /cases/{case_id}/predictions/latest/explanation/text
```

Con OpenAI deshabilitado devuelve un template local.

`confidence` es independiente de `risk_probability`: mide cobertura ponderada por importancia aprendida, recencia e historial individual. Los inputs faltantes que reducen confidence quedan registrados en `prediction_missing_features`.

Para solicitar el dato de mayor valor informativo:

```bash
curl http://localhost:8000/cases/SYN-00001/adaptive-question
```

La respuesta solo propone una pregunta cuando existe un feature template importante ausente o demasiado antiguo; de lo contrario `needs_more_information` es `false`.

Para consultar estrategias históricas del mismo caso:

```bash
curl 'http://localhost:8000/cases/PAC-001/strategies?cutoff=2026-07-31'
```

Solo se consideran eventos anteriores al cutoff del caso. Las estrategias se extraen literalmente de esos eventos y se ordenan por similitud de señales, resultado y recencia; nunca se inventan recomendaciones.
