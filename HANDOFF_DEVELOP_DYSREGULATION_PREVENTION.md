# Handoff de desarrollo: endpoints de desregulación y modelo preventivo

Fecha: 2026-08-26

## Estado de integración

- Rama integrada: `feature/dysregulation-endpoints`.
- Commit de la feature: `486f845`.
- Rama destino: `develop`.
- Commit de merge: `081d97e`.
- Merge publicado en `origin/develop`.
- Migración verificada: `0007_statistical_eval (head)`.
- Suite sobre `develop`: `49 passed` en 82,84 segundos.
- OpenAI estuvo deshabilitado durante las pruebas; costo de IA de validación: USD 0,00.
- No quedaron casos sintéticos ni intervenciones de prueba.
- Docker Compose quedó detenido; el volumen local de PostgreSQL no fue eliminado.

## Objetivo del incremento

El incremento completa el flujo para registrar desregulaciones, analizar detonantes, generar features históricas, explicar cambios de riesgo, estimar confianza longitudinal y registrar intervenciones con sus resultados.

También añade herramientas para evaluar el modelo por niño, trayectoria, cobertura y horizonte temporal, sin presentar resultados sintéticos o exploratorios como validación clínica.

## Flujo principal

```text
Seguimientos/sesiones/eventos
        ↓
FeatureBuilder point-in-time
        ↓
LogisticRiskModel
        ↓
Calibración held-out + bootstrap por niño
        ↓
Probabilidad + intervalo + confidence + umbral
        ↓
Predicción persistida y explicación
        ↓
Intervención aplicada y resultado posterior
```

Todo dato temporal respeta el cutoff. Los reportes de detonantes y respuestas adaptativas solo son visibles cuando su `recorded_at` no es posterior al corte.

## Contrato HTTP

El contrato manual está en `openapi.yaml`. Es OpenAPI 3.0.3 y contiene las mismas 22 rutas publicadas por FastAPI.

Documentación en ejecución:

- `GET /docs`: Swagger UI.
- `GET /openapi.json`: contrato generado por FastAPI.

### Desregulaciones

- `POST /cases/{case_id}/dysregulations`: crea un evento de forma idempotente mediante `client_event_id` y analiza el texto del posible detonante.
- `GET /cases/{case_id}/dysregulations`: historial con paginación, rango de fechas, intensidad y orden.
- `GET /cases/{case_id}/dysregulations/{event_id}`: detalle, tags, estrategia y predicción anterior al evento.

Tags soportados actualmente:

- `NOISE`;
- `TRANSITION`;
- `AUDITORY`.

OpenAI es opcional. Si está deshabilitado, no configurado o falla, se utiliza el analizador local por palabras clave.

### Predicciones

- `GET /cases/{case_id}/features`.
- `POST /cases/{case_id}/predict`.
- `GET /cases/{case_id}/predictions/latest`.
- `GET /cases/{case_id}/predictions/latest/explanation`.
- `GET /cases/{case_id}/predictions/latest/explanation/text`.
- `GET /cases/{case_id}/predictions/latest/change-explanation`.
- `GET /cases/{case_id}/data-quality`.
- `GET /model/info`.

La respuesta de predicción incluye:

- `risk_probability`;
- `probability_interval` aproximado al 95 %;
- `confidence`;
- `risk_level`;
- `wallet_score`;
- `decision_threshold`;
- `alert_triggered`;
- componentes y features faltantes.

### Datos adaptativos y estrategias

- `GET /cases/{case_id}/adaptive-question`.
- `POST /cases/{case_id}/adaptive-responses`.
- `GET /cases/{case_id}/strategies`.

Las estrategias se recuperan literalmente del historial del mismo caso. El sistema no inventa recomendaciones nuevas.

### Intervenciones

- `POST /cases/{case_id}/interventions`.
- `GET /cases/{case_id}/interventions`.
- `PATCH /cases/{case_id}/interventions/{intervention_id}/outcome`.
- `GET /cases/{case_id}/interventions/effectiveness`.

Las intervenciones aceptan una referencia opcional a la predicción que motivó la acción. El resultado es inmutable después del primer registro; repetir el mismo body es idempotente.

El resumen de efectividad es únicamente descriptivo y devuelve siempre:

```json
{
  "causal_effect_estimated": false,
  "reason": "DESCRIPTIVE_ONLY_NO_CONTROL_GROUP"
}
```

### Backtesting

- `POST /backtesting/run`.
- `GET /backtesting/latest`.

El backtesting es walk-forward: cada corte se entrena exclusivamente con ejemplos anteriores. Publica métricas globales, por niño, trayectoria y cobertura.

## Modelo estadístico

Versión actual del entrenamiento: `logistic-risk-v4-statistical`.

### Separación y calibración

- La división desarrollo/calibración se realiza por niño.
- El solapamiento esperado es cero.
- Se aplica calibración de Platt solo con un mínimo de 10 positivos y 20 negativos reservados.
- Si no se alcanzan esos mínimos, se conserva la probabilidad sin calibrar y se informa `INSUFFICIENT_HELD_OUT_LABELS`.

### Umbral

El umbral minimiza:

```text
FN × prediction_false_negative_cost
+ FP × prediction_false_positive_cost
```

Configuración actual: `FN=5`, `FP=1`. Si el conjunto reservado es insuficiente, se usa `0.5` con `reliable=false`.

Las iteraciones anuales mostraron que el umbral elegido no generaliza consistentemente: mejoró el costo fuera de muestra en una de tres semillas. No se debe cambiar la relación de costos sin acordar antes una sensibilidad clínica mínima.

### Confianza longitudinal

`confidence` mide calidad y estabilidad de evidencia; no es probabilidad de acierto.

Pesos actuales:

- cobertura: `0.35`;
- recencia: `0.20`;
- profundidad longitudinal: `0.15`;
- estabilidad bootstrap: `0.30`.

La profundidad usa un tamaño muestral efectivo con vida media de 180 días. La incertidumbre combina varianza entre 20 modelos bootstrap agrupados por niño y varianza del historial efectivo.

Si el modelo no contiene bootstraps, `model_stability=0`; la ausencia de estimación no se trata como estabilidad perfecta.

## Migraciones

### `0006_trigger_reports`

- idempotencia para eventos;
- reportes estructurados de detonantes;
- tags y metadata del analizador.

### `0007_statistical_eval`

- trayectoria y cobertura de cohortes sintéticas;
- umbral, alerta e intervalo en predicciones;
- tabla `intervention_records` e índices asociados.

Aplicación:

```bash
docker compose up -d
python -m alembic upgrade head
python -m alembic current
```

El resultado esperado es `0007_statistical_eval (head)`.

## Comandos operativos

```bash
# Importar datos reales
python -m app.cli import-data --dir ./data

# Analizar reportes históricos y auditar tags
python -m app.cli analyze-historical-triggers
python -m app.cli audit-tags

# Revisar suficiencia de entrenamiento
python -m app.cli audit-training-data --source REAL

# Entrenar el artefacto local
python -m app.cli train-model --source REAL --seed 42

# Consultar consumo estimado de OpenAI
python -m app.cli ai-usage

# Ejecutar API
uvicorn app.main:app --reload
```

`artifacts/` está ignorado por Git. Un checkout nuevo no recibe `model.joblib` ni `model_metadata.json`; debe ejecutar entrenamiento antes de usar los endpoints de predicción.

## Resultados disponibles

### Datos reales actuales

- 4 niños.
- 86 etiquetas elegibles.
- 6 positivos.
- Mediana longitudinal: 30,5 días.
- Backtesting real: AUC `0,344`, sensibilidad `0,20`, precisión `0,25`.
- Estado: exploratorio, no clínicamente validado.

La calibración y el umbral fiable permanecen deshabilitados con estos datos porque el conjunto reservado tiene solo un positivo.

### Iteraciones sintéticas anuales

Tres semillas, 144 niños y 52.560 seguimientos:

- AUC medio: `0,6008`;
- Brier medio calibrado: `0,0984`;
- ECE medio: `0,0146`;
- sensibilidad media: `0,2585`;
- especificidad media: `0,8095`;
- precisión media: `0,1432`.

La calibración funciona sintéticamente, pero la capacidad de detección continúa siendo insuficiente para prevención clínica.

## Reproducción de evaluaciones

```bash
python -m scripts.prevention_scenarios
python -m scripts.longitudinal_prevention_scenarios
python -m scripts.statistical_confidence_horizons
python -m scripts.multiseed_statistical_iterations --seeds 271,389,577 --cases 48 --days 365
```

Reportes relacionados:

- `PREVENTION_MODEL_ITERATION_TEST_REPORT.md`;
- `LONGITUDINAL_PREVENTION_MODEL_6_MONTH_TEST_REPORT.md`;
- `STATISTICAL_CONFIDENCE_IMPLEMENTATION_REPORT.md`;
- `MULTISEED_ANNUAL_MODEL_ITERATION_REPORT.md`;
- `FEATURE_HANDOFF_REPORT.md`.

## Verificación automatizada

```bash
$env:OPENAI_ENABLED='false'  # PowerShell
python -m pytest -q
```

Resultado al integrar: `49 passed, 2253 warnings`.

Los warnings son deprecaciones no bloqueantes de Starlette/httpx y joblib/NumPy.

## Riesgos y limitaciones abiertas

1. No existe validación clínica ni autorización para uso autónomo.
2. Los datos reales son demasiado pequeños y desbalanceados.
3. El modelo real tiene baja discriminación y sensibilidad.
4. Los tags todavía no demuestran una mejora estable de AUC.
5. Buena calibración no implica buena detección.
6. La elección del umbral requiere un acuerdo clínico explícito sobre sensibilidad y costos.
7. La efectividad de intervenciones no es causal sin comparador y seguimiento suficiente.
8. No hay autenticación ni autorización implementadas en esta versión de la API.
9. Las tablas contienen información sensible y requieren controles de acceso antes de un despliegue real.

## Próximos pasos recomendados

1. Definir sensibilidad mínima, tolerancia a falsos positivos y protocolo de escalamiento.
2. Incorporar más niños reales longitudinales y revisar manualmente etiquetas D+1.
3. Corregir el evento real sin seguimiento diario asociado.
4. Evaluar ventanas recientes de 7, 30 y 90 días para tags y tendencias.
5. Repetir calibración y umbral con una prueba independiente de mayor tamaño.
6. Registrar suficientes intervenciones y resultados antes de diseñar un análisis causal.
7. Añadir autenticación, autorización, auditoría de acceso y política de retención de datos.
8. Resolver las deprecaciones de dependencias antes de futuras actualizaciones mayores.

## Estado para la siguiente persona

- Continuar desde `develop`.
- Ejecutar `git pull --ff-only origin develop`.
- Levantar PostgreSQL y aplicar migraciones.
- Entrenar un artefacto local antes de probar predicciones.
- No interpretar los reportes sintéticos como eficacia clínica.
