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

El contrato completo está disponible en [openapi.yaml](openapi.yaml). FastAPI también publica el documento generado en `/openapi.json` y la interfaz interactiva en `/docs`.

- `GET /health`
- `GET /cases`
- `GET /cases/{case_id}`
- `GET /cases/{case_id}/timeline`
- `GET /cases/{case_id}/features?cutoff=YYYY-MM-DD`
- `POST /cases/{case_id}/dysregulations`
- `GET /cases/{case_id}/dysregulations`
- `GET /cases/{case_id}/dysregulations/{event_id}`
- `POST /cases/{case_id}/predict`
- `GET /cases/{case_id}/predictions/latest`
- `GET /cases/{case_id}/predictions/latest/explanation`
- `GET /cases/{case_id}/predictions/latest/explanation/text`
- `GET /cases/{case_id}/predictions/latest/change-explanation`
- `GET /cases/{case_id}/adaptive-question`
- `POST /cases/{case_id}/adaptive-responses`
- `GET /cases/{case_id}/strategies`
- `POST /cases/{case_id}/interventions`
- `GET /cases/{case_id}/interventions`
- `PATCH /cases/{case_id}/interventions/{intervention_id}/outcome`
- `GET /cases/{case_id}/interventions/effectiveness`
- `GET /model/info`
- `POST /backtesting/run`
- `GET /backtesting/latest`

La importación es transaccional, valida columnas, fechas y referencias, y puede ejecutarse varias veces sin duplicar registros.

### Convenciones del contrato 0.3.0

- El API almacena los timestamps como UTC y los devuelve con zona explícita (`Z`). Los parámetros de fecha (`cutoff`, `from`, `to`) representan días de `APPLICATION_TIMEZONE`, cuyo valor por defecto es `America/Santiago`.
- `POST /cases/{case_id}/dysregulations` es idempotente mediante `client_event_id`. Registrar el evento no ejecuta automáticamente una predicción: el cliente debe llamar después a `POST /cases/{case_id}/predict`.
- La respuesta de predicción incluye `prediction_id`, que debe enviarse al crear una intervención para conservar la trazabilidad. La intervención se crea por `POST` y su resultado se completa con `PATCH`; repetir exactamente una solicitud no duplica datos.
- `GET /cases/{case_id}/adaptive-question` devuelve las opciones válidas en `options`. El cliente debe enviar el `code` elegido a `POST /cases/{case_id}/adaptive-responses`; un `client_response_id` repetido de otro caso produce `409`.
- `GET /cases/{case_id}/strategies` puede devolver `strategies: []`: es una respuesta válida sin recomendaciones y no debe reemplazarse por datos demo. Las estrategias que ya existen como intervenciones se excluyen mientras permanezcan registradas.
- `GET /cases/{case_id}/predictions/latest/change-explanation` compara la predicción actual con la anterior que tenga un `data_cutoff` estrictamente menor. Las predicciones `before` y `after` del flujo adaptativo no se tratan como días distintos.

La especificación [openapi.yaml](openapi.yaml) y el documento generado por FastAPI (`/openapi.json`) deben mantenerse en la versión `0.3.0`; `/health` publica la versión efectiva, el estado de la base de datos, el modelo y la zona horaria.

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

El modelo iterativo `logistic-risk-v4-statistical` incluye los contadores históricos `NOISE`, `TRANSITION` y `AUDITORY`, junto con `sensory_trigger_history_match`. Se construyen respetando `recorded_at <= cutoff`; los eventos legacy sin reporte usan el extractor local sobre `detonante_gatillante`. Después de agregar o recalcular tags, ejecutar:

```bash
python -m app.cli analyze-historical-triggers
python -m app.cli train-model --source REAL --seed 42
```

Para revisar la calidad de la información, la suficiencia longitudinal y el consumo estimado de OpenAI:

```bash
python -m app.cli audit-tags
python -m app.cli audit-training-data --source REAL
python -m app.cli ai-usage
```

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

`confidence` mide calidad de evidencia, no el nivel de riesgo. Combina cobertura, recencia, profundidad longitudinal y estabilidad del modelo. La profundidad usa un tamaño muestral efectivo con decaimiento temporal de 180 días, por lo que distingue un mes de tres años sin asumir que datos muy antiguos valen igual que los recientes. `probability_interval` agrega la varianza del bootstrap por niño y la incertidumbre del historial efectivo; es una estimación aproximada al 95 %, no una validación clínica. Los inputs faltantes quedan registrados en `prediction_missing_features`.

El 25 % de los niños se reserva para calibración sin solapamiento con entrenamiento. La calibración y el umbral sensible al costo (`FN=5`, `FP=1`) solo se activan con al menos 10 positivos y 20 negativos reservados. Si no hay evidencia suficiente, el metadata informa `INSUFFICIENT_HELD_OUT_LABELS`, no calibra y conserva el umbral de respaldo `0.5`.

Para solicitar el dato de mayor valor informativo:

```bash
curl http://localhost:8000/cases/SYN-00001/adaptive-question
```

La respuesta solo propone una pregunta cuando existe un feature template importante ausente o demasiado antiguo; de lo contrario `needs_more_information` es `false`.

Para consultar estrategias históricas del mismo caso:

```bash
curl 'http://localhost:8000/cases/PAC-001/strategies?cutoff=2026-07-31'
```

Para registrar una nueva desregulación:

```bash
curl -X POST http://localhost:8000/cases/PAC-001/dysregulations \
  -H 'Content-Type: application/json' \
  -d '{"occurred_at":"2026-08-25T14:20:00-04:00","type":"Desregulación","intensity":"Alta","suspected_trigger_text":"Cambiamos de sala y había demasiado ruido.","strategy_applied":"Se trasladó a un espacio tranquilo","strategy_result":"Regulación Exitosa","reported_by_type":"FAMILY","client_event_id":"frontend-event-123"}'
```

El historial dedicado acepta `limit`, `offset`, `from`, `to`, `intensity` y `order=asc|desc`:

```text
GET /cases/PAC-001/dysregulations?limit=20&order=desc
```

La escala actual del frontend (`Nivel 1` a `Nivel 4`) se normaliza en `severity_level`. El frontend puede continuar enviando solamente el texto en `intensity`. El filtro textual reconoce también los valores históricos Leve/Moderada/Severa, por lo que una consulta por Nivel 3 incluye episodios antiguos equivalentes. También se puede consultar directamente:

```text
GET /cases/PAC-001/dysregulations?severity_level=3
```

Nivel 3 y Nivel 4 generan la señal `HIGH_ALERT`. El valor fijo `Acompañamiento sin apoyo específico` del formulario breve se conserva en el evento para trazabilidad, pero no se reutiliza como cuidado sugerido.

La comparación entre la predicción actual y la anterior está disponible en:

```text
GET /cases/PAC-001/predictions/latest/change-explanation
```

Para evaluar prevención sin inferir causalidad antes de tiempo, cada acción aplicada puede vincularse con una predicción y luego registrar su resultado:

```bash
curl -X POST http://localhost:8000/cases/PAC-001/interventions \
  -H 'Content-Type: application/json' \
  -d '{"occurred_at":"2026-08-26T10:00:00-04:00","intervention_type":"PAUSA_SENSORIAL","description":"Traslado a espacio de baja estimulación","adherence":"APPLIED","prediction_id":1,"client_intervention_id":"intervention-123"}'
```

`GET /cases/{case_id}/interventions/effectiveness` resume resultados observados por tipo de intervención. Siempre devuelve `causal_effect_estimated=false`: sin grupo de comparación y suficiente seguimiento solo corresponde análisis descriptivo.

Solo se consideran eventos anteriores al cutoff del caso. Las estrategias se extraen literalmente de esos eventos y se ordenan por similitud de señales, resultado y recencia; nunca se inventan recomendaciones.
