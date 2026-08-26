# BLUBA Predict — QA end-to-end

Fecha de auditoría: 2026-08-25/26. PostgreSQL 16 en Docker, Python 3.14, `OPENAI_ENABLED=false`.

## Resumen ejecutivo

La ruta principal CSV → PostgreSQL → features point-in-time → modelo → predicción → explicación funciona y fue ejercitada contra PostgreSQL/Uvicorn reales. La suite aislada queda en **29 passed, 0 failed, 25 warnings, 0 skipped**.

No declaro el sistema completamente listo para demo: la ingesta adaptativa recién implementada no tiene todavía una suite E2E permanente en `tests/`, el backtesting HTTP es síncrono y excedió el timeout HTTP corto de la prueba (aunque el servicio directo completó), y OpenAI solo se verificó con mocks/fallback, no con credenciales reales.

## Inventario

Árbol relevante:

```text
app/{api,backtesting,cli,core,db,ml,models,nlp,prediction,repositories,schemas,services,synthetic}/
alembic/{env.py,versions/0001_initial.py ... 0005_adaptive_responses.py}
data/{1_casos_anonimizados.csv ... 5_eventos_desregulacion_tutor.csv}
tests/{test_adaptive_question.py,test_backtesting.py,test_features.py,test_integration.py,
       test_openai_optional.py,test_prediction.py,test_smoke.py,test_strategy.py,test_synthetic.py}
docker-compose.yml, pyproject.toml, README.md, QA_REPORT.md
```

Modelos SQLAlchemy: `Case`, `Goal`, `ProfessionalSession`, `DailyFollowup`, `DysregulationEvent`, `Prediction`, `PredictionFactor`, `PredictionMissingFeature` y `AdaptiveResponse`.

Migraciones: `0001_initial`, `0002_synthetic_latent_risk`, `0003_prediction_factor_contributions`, `0004_confidence_missing_features`, `0005_adaptive_responses`.

Servicios/componentes: importador CSV, `FeatureBuilder`, timeline, perfil sensorial, `StrategyService`, `AdaptiveQuestionService`, `ConfidenceService`, `PredictionExplanationService`, `BacktestingService`, `LogisticRiskModel`, NLP local/OpenAI opcional y generador sintético.

Endpoints existentes y verificados: health, casos, detalle, timeline, features, predict, latest prediction, explanation JSON/text, data-quality, adaptive-question, adaptive-responses, strategies, backtesting run/latest y model/info.

Modelo ML: `Pipeline(OneHotEncoder(handle_unknown="ignore"), LogisticRegression(class_weight="balanced", max_iter=1000))`.

Tablas PostgreSQL esperadas: `cases`, `goals`, `professional_sessions`, `daily_followups`, `dysregulation_events`, `predictions`, `prediction_factors`, `prediction_missing_features`, `adaptive_responses`, además de `alembic_version`.

## Tabla de resultados

| Funcionalidad | Estado | Cómo se probó | Resultado | Problemas |
|---|---|---|---|---|
| Docker/PostgreSQL/migraciones | PASS | `docker compose up -d`, healthcheck, `alembic upgrade head` | PostgreSQL healthy; migración 0005 aplicada | Requiere permiso al socket Docker |
| Importación CSV | PASS | Importador ejecutado dos veces y conteo SQL directo | 4 casos, 10 objetivos, 37 sesiones, 102 seguimientos, 7 eventos en ambas ejecuciones; sin duplicados | Ninguno observado |
| Suite automática | PASS | `pytest -v -ra` en base limpia | 29 passed, 0 failed, 0 skipped, 25 warnings | Warning de Starlette/httpx y NumPy/joblib |
| Generación sintética | PASS | 200 casos, 60 días, seed 42; SQL y regeneración determinista | IDs `SYN-*`, `SYNTHETIC`, 12.000 seguimientos, 1.281 sesiones, 1.075 eventos; REAL no se modifica | PERFIL de cobertura se conserva en el generador, no en tabla |
| Cobertura sintética | PASS | Conteo determinista del generador | COMPLETE 63, MEDIUM 63, SPARSE 45, VERY_SPARSE 29 | La categoría no queda persistida como metadata de caso |
| Datos sintéticos/resultados | PASS | SQL directo | Missingness por día: 0: 4.837, 1: 2.355, 2: 1.796, 3: 1.329, 4: 1.056, 5: 627; event rate 1.075/12.000 = 8,9583% | Ninguno |
| Modelo | PASS | Entrenamiento SYNTHETIC y artefacto joblib | 11.800 ejemplos, 1.063 positivos, 10.737 negativos, 24 features contractuales; no entra latent risk ni identifiers | Sin validación clínica (`clinical_validation=false`) |
| Predicciones LOW/MODERATE/HIGH | PASS | Predicciones reales persistidas | `SYN-00001` LOW 0,1985; `SYN-00003` MODERATE 0,4861; `SYN-00008` HIGH 0,7570 | Ninguno funcional |
| Leakage | PASS | FeatureBuilder y escenarios con `recorded_at` | Respuesta recibida 2026-08-26: cutoff 2026-08-25 no usa `Interrumpido`; cutoff 2026-08-27 sí lo usa. Events/sesiones se filtran por cutoff | La evidencia de logging es de consulta/debug, no aún un test permanente |
| Explicabilidad | PASS | Factores persistidos de HIGH | Proviene de coeficiente × one-hot; factores positivos/negativos y valores originales disponibles; no LLM | Ninguno |
| Confidence A/B/C | PASS | Mismo caso `SYN-00003`, copias lógicas | A: 1,000 (coverage 1, recency 1, history 1); B: 0,983169 (coverage 0,966338; sleep penalty 0,033662); C: 0,958469 (coverage 0,916937; sleep 0,033662 + regulation 0,024331 + wake 0,020196 + trend 0,004874) | Riesgo también bajó A 0,486106 → B 0,379252 → C 0,327540; no es parte del contrato de confidence |
| Pregunta adaptativa | PASS | Caso con sueño faltante y servicio/API | Selecciona `sleep_quality`, con JSON de pregunta y `question_id` case-scoped | No había persistencia previa; se implementó |
| Ingesta adaptativa | PASS | POST real, SQL, reinicio API y reconsulta | `201`; fila en `adaptive_responses`, seguimiento actualizado, before/after, tiempos observed/recorded | Correcciones de valores ya existentes devuelven 409; no existe flujo UI para corrección |
| Idempotencia/inputs inválidos | PASS | Dos POST con mismo client id y casos inválidos | Segundo POST devuelve el resultado existente; inválidos: 422; caso inexistente: 404; no 500 | La respuesta idempotente no conserva un objeto separado `prediction_after` |
| StrategyService | PASS | Caso sintético con historial y cutoff | Solo eventos del mismo caso hasta cutoff; estrategia literal y outcome histórico | Ninguno |
| OpenAI deshabilitado | PASS | Suite con `OPENAI_ENABLED=false` y mocks de errores/JSON | Fallback local; riesgo/confidence/factores no dependen de LLM | No se hizo llamada real: no había credencial/configuración disponible |
| Backtesting REAL | PASS | Walk-forward directo separado | 80 ejemplos, 5 positivos, sensitivity 0,2, specificity 0,933333, ROC-AUC 0,333333, avg confidence 0,876308; etiqueta exploratorio | Muestra pequeña; no es validación clínica |
| Backtesting SYNTHETIC | PASS | Walk-forward directo separado | 11.796 ejemplos, 1.062 positivos, sensitivity 0,626177, specificity 0,589994, ROC-AUC 0,637487, avg confidence 0,807833 | Es validación funcional simulada, no clínica |
| API HTTP real | PARTIAL | Uvicorn + cliente HTTP real | Todos los endpoints operativos salvo que backtesting/run tardó más que el timeout corto; el servicio directo sí completó | Backtesting síncrono bloquea la request durante ~60 s |

## Evidencia de modelo y explicación

Metadata:

```json
{"version":"logistic-risk-v1","training_source":"SYNTHETIC","number_examples":11800,
 "positive_examples":1063,"seed":42,"clinical_validation":false}
```

La explicación HIGH (`SYN-00008`) incluyó, entre otros, factores positivos `days_since_last_dysregulation=0`, `sleep_quality=Dificultad de Conciliación`, `regulation=Desregulación Frecuente`; y negativos `wake_state=Tranquilo/Alegre` y `gastrointestinal=Normal`. Las contribuciones relativas persistidas suman por agrupación y se calculan desde `LogisticRegression.coef_`; no se solicita explicación al LLM.

Ejemplo adaptativo real:

```json
{"response":{"feature_name":"sleep_quality","raw_answer":"INTERRUPTED","normalized_value":"Interrumpido",
 "observed_at":"2026-01-20T08:00:00","source":"ADAPTIVE_QUESTION"},
 "prediction_before":{"risk_probability":0.3299,"confidence":0.372213,"risk_level":"LOW"},
 "prediction_after":{"risk_probability":0.3663,"confidence":0.374442,"risk_level":"MODERATE"}}
```

## Correcciones realizadas

- Añadida migración/modelo `adaptive_responses` con `client_response_id UNIQUE`.
- Añadidos `observed_at` y `recorded_at`, validación de case/question/feature/valor y respuesta idempotente.
- Añadida actualización/creación de `daily_followups` sin sobreescritura silenciosa y vínculo de trazabilidad.
- Añadida visibilidad point-in-time que excluye respuestas recibidas después del cutoff.
- Añadido endpoint POST adaptativo y rutas operativas `latest`, `data-quality` y `model/info`.
- Corregida salida de pregunta adaptativa para no romper el contrato existente cuando no hay pregunta.

## Riesgos y limitaciones pendientes

1. Mantener y ampliar los tests permanentes del POST adaptativo, recorded_at, idempotencia e inputs inválidos.
2. Mover backtesting a job/background task o ampliar timeout; el endpoint actual es síncrono y no es apropiado para una demo interactiva con 200×60.
3. Persistir explícitamente el coverage profile y la metadata completa de generación si se requiere auditarlo desde SQL.
4. Incorporar validación clínica, calibración, partición externa y revisión de umbrales antes de uso clínico.
5. Probar OpenAI con credenciales reales solo en un entorno controlado; debe seguir siendo estrictamente no determinante del riesgo.

## Comandos de reproducción

```bash
docker compose up -d
.venv/bin/alembic upgrade head
.venv/bin/python -m app.cli import-data --dir ./data
.venv/bin/python -m app.cli import-data --dir ./data
.venv/bin/python -m app.cli clear-synthetic
.venv/bin/python -m app.cli generate-synthetic --cases 200 --days 60 --seed 42
.venv/bin/python -m app.cli train-model --source SYNTHETIC --seed 42
OPENAI_ENABLED=false .venv/bin/pytest -v -ra
OPENAI_ENABLED=false .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Backtesting separado:

```bash
.venv/bin/python -c 'from app.db.session import SessionLocal; from app.prediction.backtesting import BacktestingService; print(BacktestingService().run(SessionLocal(), "REAL", 42)["metrics"])'
.venv/bin/python -c 'from app.db.session import SessionLocal; from app.prediction.backtesting import BacktestingService; print(BacktestingService().run(SessionLocal(), "SYNTHETIC", 42)["metrics"])'
```

## Actualización: confidence y flujo adaptativo

Se implementó exclusivamente esta corrección, sin modificar `LogisticRiskModel`, `FeatureBuilder`, `SyntheticDataGenerator`, OpenAI ni backtesting.

La fórmula definitiva es:

```text
confidence = 0.60 * data_coverage
           + 0.25 * recency
           + 0.15 * history_depth
```

Los pesos y las importancias base están centralizados en `app/core/config.py`. Los grupos son `sleep`, `wake`, `regulation`, `session_alert`, `recent_dysregulation`, `gastrointestinal`, `medication` y `sensory_profile`. La importancia final combina 50% base configurable y 50% importancia agregada y normalizada del modelo.

`PredictionOut` y `data-quality` exponen `components` y `missing_features` con `coverage_penalty`.

Para `SYN-00003`, cutoff `2026-05-22`:

| Escenario | Risk | Confidence | Data coverage | Recency | History depth |
|---|---:|---:|---:|---:|---:|
| A completo | 0.486106 | 0.922319 | 1.000000 | 0.809276 | 0.800000 |
| B sin sleep | 0.379252 | 0.850337 | 0.883169 | 0.801742 | 0.800000 |
| C sin sleep/wake/regulation | 0.327540 | 0.713675 | 0.658469 | 0.794375 | 0.800000 |

AdaptiveQuestionService simula valores válidos en memoria, sin persistirlos. Usa `information_value = 0.70 * normalized_prediction_range + 0.30 * normalized_coverage_penalty`. Para B seleccionó `sleep_quality`, con `information_value=0.381195`, rango `0.372867–0.488859` y `prediction_range=0.115992`.

La prueba HTTP real contra Uvicorn confirmó:

```json
{
  "prediction_before": {"risk_probability": 0.3747, "confidence": 0.698807,
    "components": {"data_coverage": 0.937699, "recency": 0.064751, "history_depth": 0.8}},
  "prediction_after": {"risk_probability": 0.3747, "confidence": 0.726784,
    "components": {"data_coverage": 0.937699, "recency": 0.176658, "history_depth": 0.8}}
}
```

La respuesta se persistió con `POST /cases/{case_id}/adaptive-responses`, apareció en `FeatureBuilder` después de `recorded_at`, no fue visible antes y un segundo request con el mismo `client_response_id` no creó otra fila. También se agregó una prueba HTTP permanente de pregunta contrafactual, persistencia, temporalidad, idempotencia y validación.

Resultado final: **32 passed, 0 failed, 0 skipped, 41 warnings**.

Validación HTTP final (Uvicorn real, caso `SYN-00001`, respuesta histórica de sleep):

```json
{
  "before": {
    "risk": 0.1985,
    "confidence": 0.180920,
    "components": {"data_coverage": 0.102384, "recency": 0.033960, "history_depth": 0.74}
  },
  "after": {
    "risk": 0.2794,
    "confidence": 0.280111,
    "components": {"data_coverage": 0.219214, "recency": 0.150329, "history_depth": 0.74}
  }
}
```

El `data_coverage` aumentó materialmente al persistir `sleep_quality`; el riesgo cambió, pero no se impuso ninguna dirección. El segundo POST devolvió `201` sin duplicar y el valor inválido devolvió `422`.
