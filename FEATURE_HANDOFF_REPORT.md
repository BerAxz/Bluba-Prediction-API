# Feature handoff report — desregulaciones y cambio de riesgo

## Estado

Implementación realizada en la rama `feature/dysregulation-endpoints`.

La validación E2E contra PostgreSQL/Uvicorn fue completada. También se ejecutó la suite completa en el entorno local.

## Cambios de base de datos

La migración `0006_trigger_reports` agrega:

- `dysregulation_events.client_event_id`, único y nullable para conservar eventos legacy.
- `dysregulation_trigger_reports` con texto original, procedencia, timestamps y estado de análisis.
- `dysregulation_trigger_tags` con tag, confidence y extractor.

Los eventos originales importados desde CSV no se modifican. Si no tienen report, el historial utiliza `detonante_gatillante` como fallback.

## Endpoints nuevos

### Registrar una desregulación

`POST /cases/{case_id}/dysregulations`

Request:

```json
{
  "occurred_at": "2026-08-25T14:20:00-04:00",
  "type": "Desregulación",
  "intensity": "Alta",
  "suspected_trigger_text": "Cambiamos de sala y había demasiado ruido.",
  "strategy_applied": "Se trasladó a un espacio tranquilo",
  "strategy_result": "Regulación Exitosa",
  "reported_by_type": "FAMILY",
  "client_event_id": "frontend-event-123"
}
```

El texto original se guarda en `raw_text`. El `client_event_id` evita duplicados y produce `409` si ya pertenece a otro caso.

### Historial

`GET /cases/{case_id}/dysregulations`

Soporta `limit`, `offset`, `from`, `to`, `intensity` y `order=asc|desc`. Por defecto ordena descendente y devuelve 20 elementos.

### Detalle

`GET /cases/{case_id}/dysregulations/{event_id}`

Devuelve evento, análisis de detonante, estrategia y la última predicción cuyo `data_cutoff` es anterior al evento.

### Cambio de riesgo

`GET /cases/{case_id}/predictions/latest/change-explanation`

Compara las dos últimas predicciones, calcula dirección y delta en puntos porcentuales, y devuelve cambios de features con labels humanos. Si no existe predicción anterior devuelve `comparison_supported=false`. Si cambió la versión del modelo devuelve `MODEL_VERSION_CHANGED`.

## Servicios

- `KeywordTriggerAnalyzer`: extractor local determinístico.
- `OpenAITriggerAnalyzer`: salida JSON validada contra un catálogo cerrado.
- `RiskChangeExplanationService`: comparación de predicciones y contribuciones.
- `FeatureBuilder`: agrega contadores históricos mínimos de `NOISE`, `TRANSITION` y `AUDITORY`.
- `StrategyService`: reutiliza tags persistidos respetando el cutoff.
- CLI `analyze-historical-triggers`: backfill idempotente para eventos legacy.

## Features de tags para iteraciÃ³n

El modelo `logistic-risk-v3-tags-quality` recibe estas features derivadas:

```text
historical_trigger_noise_count
historical_trigger_transition_count
historical_trigger_auditory_count
sensory_trigger_history_match
```

Los contadores incluyen Ãºnicamente reportes con `recorded_at <= cutoff`. Para eventos legacy sin reporte se aplica el extractor local sobre `detonante_gatillante`. Un valor `0` significa que no hubo coincidencias visibles; `__MISSING__` se reserva para `sensory_trigger_history_match` cuando todavÃ­a no existe historial visible de detonantes.

El entrenamiento debe regenerarse despuÃ©s del backfill o de incorporar nuevos reportes:

```text
python -m app.cli analyze-historical-triggers
python -m app.cli train-model --source REAL --seed 42
```

Los artefactos anteriores se pueden leer de forma compatible, pero no usan los tags hasta entrenar la versiÃ³n nueva.

Esta iteraciÃ³n agrega auditorÃ­a de tags (`python -m app.cli audit-tags`) y validaciÃ³n cruzada comparando el modelo con tags contra el mismo modelo sin esas features. El dataset real sigue siendo pequeÃ±o, por lo que las mÃ©tricas se consideran exploratorias.

El consumo de OpenAI se registra en `artifacts/openai_usage.jsonl` cuando la respuesta incluye tokens. Puede resumirse con `python -m app.cli ai-usage`. El total real de la cuenta debe confirmarse en el dashboard de OpenAI; el repositorio solo puede estimar el costo de las llamadas que quedaron registradas.

## OpenAI

OpenAI solamente analiza lenguaje natural. No calcula riesgo, no diagnostica y no genera estrategias.

Ante timeout, rate limit, JSON inválido, tag desconocido o configuración ausente se utiliza `KeywordTriggerAnalyzer` y el reporte queda marcado como `FALLBACK`.

## Point-in-time

Los cutoffs internos aceptan fecha o timestamp. Los reportes y respuestas adaptativas se consideran visibles únicamente cuando:

```text
recorded_at <= cutoff
```

Por ejemplo, un texto registrado a las 14:35 no aparece en un cutoff de las 14:30, pero sí en uno de las 15:00.

## Tests ejecutados

La suite tambiÃ©n valida que las features de tags pertenezcan al contrato del modelo, respeten el cutoff y se codifiquen en el pipeline.

Pasaron 39 tests de la suite completa, incluyendo las pruebas específicas de esta feature:

- extracción de tags;
- tags cerrados;
- fallback ante tag desconocido;
- point-in-time;
- comparación de riesgo;
- cambio de versión de modelo;
- tests existentes de OpenAI opcional.

Comandos verificados:

```text
python -m compileall -q app alembic tests
python -m alembic heads
python -m pytest -q
python -m alembic upgrade head
python -m app.cli import-data --dir .\data
python -m app.cli train-model --source REAL --seed 42
python -m app.cli analyze-historical-triggers
```

Resultado de la suite: `40 passed, 49 warnings`.

El entrenamiento real generÃ³ `logistic-risk-v3-tags-quality` con 86 ejemplos, 6 positivos y 40 filas con al menos un contador de tag no nulo. El backtesting real procesÃ³ 80 ejemplos histÃ³ricos.

El backfill histórico fue idempotente: primera ejecución `7 events / 13 tags`; segunda ejecución `0 events / 0 tags`.

El flujo HTTP E2E verificó health, POST, idempotencia, historial, detalle, filtros, errores `404/409/422`, predicción previa, ausencia de predicción anterior y `change-explanation`.

## Ejemplo de tags

Texto:

```text
Cambiamos de sala, había mucho ruido y estaba cansado.
```

Tags locales esperados:

```text
ENVIRONMENT_CHANGE, NOISE, AUDITORY, FATIGUE
```

## Limitaciones

- El modelo mantiene `clinical_validation=false`; las predicciones de demo no representan validación clínica.
- La suite genera warnings de compatibilidad de `httpx/Starlette` y de NumPy/joblib, sin fallos.
