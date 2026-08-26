# Handoff de desarrollo — BLUBA Predict
## Explicación dinámica del riesgo, registro inteligente de desregulaciones e historial

### 1. Contexto del proyecto

BLUBA Predict es un backend en FastAPI + PostgreSQL que actualmente:

- importa los datasets originales de BLUBA;
- genera datos sintéticos;
- construye features point-in-time;
- utiliza `LogisticRegression` para estimar riesgo;
- genera Billetera Sensorial;
- calcula confidence separadamente del riesgo;
- explica qué variables influyen en una predicción;
- identifica información faltante;
- genera preguntas adaptativas;
- persiste respuestas adaptativas;
- recupera estrategias históricas;
- mantiene soporte opcional para OpenAI;
- realiza backtesting REAL y SYNTHETIC.

### Principio fundamental

La IA generativa **no calcula el riesgo**.

La separación debe mantenerse:

**Modelo predictivo**
→ calcula riesgo.

**Servicios determinísticos**
→ calculan confidence, factores, temporalidad, historial y estrategias.

**IA generativa**
→ procesa lenguaje natural, estructura texto y genera explicaciones comprensibles.

---

# 2. Objetivo de este handoff

Implementar tres nuevas áreas:

1. Explicación dinámica de por qué el riesgo actual es el que es y por qué cambió respecto de una predicción anterior.
2. Registro de la percepción del usuario sobre qué pudo provocar una desregulación, con análisis estructurado mediante IA.
3. Endpoints dedicados para registrar y consultar el historial de desregulaciones.

Todas las funcionalidades deben quedar conectadas a PostgreSQL y cubiertas por tests.

---

# 3. FEATURE A — Explicación dinámica del riesgo

Actualmente existe `PredictionExplanationService`, que explica qué variables influyen en una predicción individual.

Esto debe conservarse.

Sin embargo, hay que diferenciar dos conceptos en API y frontend.

## A.1. "Qué influye en el riesgo actual"

Responde:

> ¿Qué factores están influyendo en la estimación de hoy?

Debe utilizar la explicación de la predicción actual.

Ejemplo:

```json
{
  "risk_probability": 0.76,
  "factors": [
    {
      "feature": "sleep_quality",
      "label": "Calidad del sueño",
      "value": "Interrumpido",
      "direction": "INCREASE",
      "relative_contribution": 0.38
    },
    {
      "feature": "regulation",
      "label": "Regulación general",
      "value": "Desregulación frecuente",
      "direction": "INCREASE",
      "relative_contribution": 0.29
    },
    {
      "feature": "wake_state",
      "label": "Modo de despertar",
      "value": "Irritable",
      "direction": "INCREASE",
      "relative_contribution": 0.18
    }
  ]
}
```

Los factores deben ser completamente dinámicos.

Nunca hardcodear en frontend:

- Calidad del sueño.
- Regulación.
- Modo de despertar.

Otro niño podría tener como principales factores:

- desregulación reciente;
- alerta posterior a sesión;
- contexto sensorial;
- gastrointestinal;
- cambios de rutina.

Incluso el mismo niño puede tener factores diferentes mañana.

El frontend solamente renderiza lo que entrega el backend.

---

# 4. FEATURE B — "Por qué subió/bajó el riesgo"

La interfaz actualmente utiliza el concepto:

> "Por qué subió el riesgo"

Eso NO debe ser equivalente a `PredictionExplanationService`.

Para afirmar que el riesgo "subió" hay que comparar dos predicciones.

Crear:

```text
RiskChangeExplanationService
```

Debe comparar:

```text
predicción anterior
vs.
predicción actual
```

Ejemplo:

```text
Ayer:
riesgo = 0.43

Hoy:
riesgo = 0.71

Cambio:
+28 puntos porcentuales
```

Luego identificar qué features cambiaron entre ambas predicciones.

Ejemplo:

```text
sleep_quality
Reparador → Interrumpido

regulation
Estable → Desregulación frecuente

wake_state
Tranquilo → Irritable
```

---

# 5. Endpoint de cambio de riesgo

Agregar:

```http
GET /cases/{case_id}/predictions/latest/change-explanation
```

Respuesta propuesta:

```json
{
  "case_id": "PAC-002",

  "previous_prediction": {
    "id": 101,
    "risk_probability": 0.43,
    "created_at": "..."
  },

  "current_prediction": {
    "id": 108,
    "risk_probability": 0.71,
    "created_at": "..."
  },

  "risk_change": {
    "direction": "INCREASE",
    "delta_probability_points": 28.0
  },

  "main_changes": [
    {
      "feature": "sleep_quality",
      "label": "Calidad del sueño",
      "previous_value": "Reparador",
      "current_value": "Interrumpido",
      "direction": "INCREASE",
      "relative_change_contribution": 0.46
    },
    {
      "feature": "regulation",
      "label": "Regulación general",
      "previous_value": "Estable",
      "current_value": "Desregulación frecuente",
      "direction": "INCREASE",
      "relative_change_contribution": 0.33
    },
    {
      "feature": "wake_state",
      "label": "Modo de despertar",
      "previous_value": "Tranquilo",
      "current_value": "Irritable",
      "direction": "INCREASE",
      "relative_change_contribution": 0.21
    }
  ]
}
```

---

# 6. Regla importante para los porcentajes del frontend

No llamar:

```text
+48%
```

a algo que no representa literalmente 48 puntos porcentuales de riesgo.

Diferenciar:

```text
relative_contribution = 0.48
```

de:

```text
risk_probability_delta = 0.48
```

Son conceptos diferentes.

En frontend utilizar preferentemente:

> 48 % del cambio explicado

o simplemente una barra relativa.

Nunca:

> aumentó el riesgo en 48 %

salvo que matemáticamente represente exactamente eso.

---

# 7. Comparaciones entre modelos

Solo comparar explicaciones directamente si ambas predicciones fueron generadas con una versión compatible del modelo.

Si:

```text
previous.model_version != current.model_version
```

devolver:

```json
{
  "comparison_supported": false,
  "reason": "MODEL_VERSION_CHANGED"
}
```

Puede seguir mostrándose la explicación de la predicción actual.

---

# 8. FEATURE C — Registro de una nueva desregulación

En el frontend existe o existirá una sección:

> Historial de desregulaciones

y un formulario para registrar una nueva.

El usuario podrá ingresar:

- fecha y hora;
- intensidad;
- tipo;
- estrategia aplicada;
- resultado;
- texto libre indicando qué cree que provocó la desregulación.

Ejemplo de texto:

> "Creo que se alteró porque cambiamos de sala y había demasiado ruido. Ya venía cansado desde la mañana."

Este texto constituye una señal extremadamente valiosa.

Debe persistirse primero en bruto y posteriormente analizarse.

---

# 9. No reemplazar el texto original por IA

Nunca perder:

```text
"Creo que se alteró porque cambiamos de sala y había demasiado ruido..."
```

La IA genera una representación adicional.

El texto humano original siempre es la fuente trazable.

---

# 10. Nueva tabla: `dysregulation_trigger_reports`

Crear migración Alembic.

Tabla propuesta:

```text
dysregulation_trigger_reports
```

Campos:

```text
id

case_id FK -> cases

event_id FK -> dysregulation_events

raw_text

reported_by_type
FAMILY
PROFESSIONAL
EDUCATIONAL
OTHER

observed_at

recorded_at

analysis_status
PENDING
ANALYZED
FALLBACK
FAILED

analysis_model nullable

analysis_version nullable

created_at
updated_at
```

El texto puede ser opcional al registrar una desregulación.

---

# 11. Tags estructurados del detonante

Crear tabla:

```text
dysregulation_trigger_tags
```

Campos:

```text
id

trigger_report_id FK

tag

confidence nullable

extractor

created_at
```

Tags iniciales permitidos:

```text
AUDITORY
TACTILE
VISUAL
OLFACTORY
GUSTATORY
VESTIBULAR
PROPRIOCEPTIVE

NOISE
CROWD
ROUTINE_CHANGE
TRANSITION
FOOD
SOCIAL_INTERACTION
FATIGUE
SLEEP
FRUSTRATION
WAITING
UNEXPECTED_EVENT
HIGH_ALERT
ENVIRONMENT_CHANGE
UNKNOWN
```

Utilizar Enum o catálogo centralizado.

NO permitir que OpenAI agregue tags arbitrarios.

---

# 12. Analizador de detonantes

Crear interfaz:

```text
TriggerAnalysisService
```

Implementaciones:

```text
KeywordTriggerAnalyzer
OpenAITriggerAnalyzer
```

Debe seguir el patrón de NLP ya existente.

OpenAI será opcional.

Si:

```text
OPENAI_ENABLED=false
```

utilizar `KeywordTriggerAnalyzer`.

Si OpenAI falla:

```text
timeout
rate limit
invalid JSON
network error
```

usar fallback automáticamente.

---

# 13. Structured Output esperado de IA

Entrada:

```text
"Creo que se alteró porque cambiamos de sala y había demasiado ruido.
Ya venía cansado desde la mañana."
```

Salida:

```json
{
  "tags": [
    {
      "tag": "ENVIRONMENT_CHANGE",
      "confidence": 0.93
    },
    {
      "tag": "NOISE",
      "confidence": 0.96
    },
    {
      "tag": "AUDITORY",
      "confidence": 0.89
    },
    {
      "tag": "FATIGUE",
      "confidence": 0.83
    }
  ]
}
```

La IA NO debe devolver:

```text
diagnóstico
tratamiento
recomendación clínica
probabilidad de desregulación
```

Solamente señales estructuradas.

---

# 14. Regla temporal CRÍTICA

Una descripción escrita después de una desregulación NO puede utilizarse para predecir esa misma desregulación.

Ejemplo:

```text
evento:
14:20

texto registrado:
14:35
```

La información solo puede participar en predicciones posteriores a:

```text
recorded_at = 14:35
```

Nunca debe contaminar el backtesting anterior.

El conocimiento obtenido del evento pasa a formar parte del historial para FUTURAS predicciones.

---

# 15. Cómo utilizar esos tags en el futuro

Agregar al feature engineering histórico agregaciones como:

```text
historical_trigger_noise_count

historical_trigger_transition_count

historical_trigger_auditory_count

days_since_last_similar_trigger

historical_trigger_match_current_context
```

No agregar cientos de features.

Priorizar features interpretables.

El modelo puede aprender, por ejemplo:

> En este niño existe historial reiterado de desregulación asociado a ruido.

Esto potencia la personalización.

---

# 16. Relación con el perfil sensorial

El sistema debe poder comparar:

```text
perfil_sensorial_predominante
```

contra:

```text
trigger_tags históricos
```

Ejemplo:

```text
perfil:
Hipersensible Auditivo

historial:
AUDITORY
NOISE
AUDITORY
NOISE
```

Crear un indicador interpretable:

```text
sensory_trigger_history_match
```

Pero evitar reglas clínicas rígidas.

La coincidencia es una feature para el modelo, no un diagnóstico.

---

# 17. FEATURE D — Endpoint para registrar una desregulación

Agregar:

```http
POST /cases/{case_id}/dysregulations
```

Request:

```json
{
  "occurred_at": "2026-08-25T14:20:00-04:00",
  "type": "Desregulación",
  "intensity": "Alta",

  "suspected_trigger_text":
    "Creo que se alteró porque cambiamos de sala y había demasiado ruido.",

  "strategy_applied":
    "Se trasladó a un espacio tranquilo",

  "strategy_result":
    "Regulación Exitosa",

  "reported_by_type":
    "FAMILY",

  "client_event_id":
    "uuid-del-frontend"
}
```

`client_event_id` debe ser UNIQUE para idempotencia.

---

# 18. Flujo del POST

Ejecutar:

```text
Request
   ↓
validación
   ↓
crear DysregulationEvent
   ↓
guardar texto original
   ↓
crear TriggerReport
   ↓
analizar tags
   ↓
guardar TriggerTags
   ↓
commit
```

Opcionalmente después del commit:

```text
recalcular nueva predicción
```

Pero recordar:

el evento recién registrado es información histórica conocida desde ese momento.

Nunca usarlo retroactivamente.

---

# 19. Respuesta propuesta

```json
{
  "event": {
    "id": "EVT-...",
    "occurred_at": "...",
    "intensity": "Alta"
  },

  "trigger_report": {
    "raw_text":
      "Creo que se alteró porque cambiamos de sala y había demasiado ruido.",

    "analysis_status": "ANALYZED",

    "tags": [
      {
        "tag": "ENVIRONMENT_CHANGE",
        "confidence": 0.93
      },
      {
        "tag": "NOISE",
        "confidence": 0.96
      },
      {
        "tag": "AUDITORY",
        "confidence": 0.89
      }
    ]
  }
}
```

---

# 20. FEATURE E — Historial de desregulaciones

Crear endpoint dedicado.

```http
GET /cases/{case_id}/dysregulations
```

No obligar al frontend a reconstruir el historial desde `/timeline`.

---

# 21. Query params

Soportar:

```text
limit
offset

from
to

intensity

order
```

Default:

```text
order=desc
limit=20
```

---

# 22. Respuesta del historial

```json
{
  "case_id": "PAC-002",

  "total": 7,

  "items": [
    {
      "event_id": "EVT-007",

      "occurred_at": "2026-08-25T14:20:00",

      "type": "Desregulación",

      "intensity": "Alta",

      "suspected_trigger": {
        "raw_text":
          "Creo que fue por el ruido y el cambio de sala.",

        "tags": [
          "AUDITORY",
          "NOISE",
          "ENVIRONMENT_CHANGE"
        ]
      },

      "strategy": {
        "description":
          "Se trasladó a espacio tranquilo",

        "result":
          "Regulación Exitosa"
      }
    }
  ]
}
```

---

# 23. Endpoint detalle

Agregar:

```http
GET /cases/{case_id}/dysregulations/{event_id}
```

Debe devolver información más completa.

Ejemplo:

```json
{
  "event": {...},

  "trigger_analysis": {...},

  "strategy": {...},

  "context": {
    "prediction_before_event": {
      "risk_probability": 0.74,
      "confidence": 0.86
    }
  }
}
```

`prediction_before_event` debe ser la última predicción cuya fecha sea ANTERIOR al evento.

Nunca seleccionar una posterior.

Esto permitirá mostrar en frontend:

> BLUBA había estimado riesgo elevado antes de este evento.

---

# 24. Historial y aprendizaje

Cada nueva desregulación debe alimentar:

```text
detonantes históricos
+
estrategias aplicadas
+
resultado de estrategias
+
patrón individual
```

Esto debe poder ser utilizado por `StrategyService`.

Ejemplo:

```text
Evento histórico:
ruido

Estrategia:
espacio tranquilo

Resultado:
Regulación Exitosa
```

En una situación futura similar:

```text
NOISE
AUDITORY
```

el sistema puede recuperar:

> En situaciones similares anteriormente se registró como efectiva la reducción de estímulos y el uso de un espacio tranquilo.

Nunca generar una estrategia nueva desde OpenAI.

---

# 25. FEATURE F — Frontend "Factores de riesgo"

Crear contratos separados para:

### Vista 1

```text
FACTORES QUE INFLUYEN HOY
```

API:

```http
GET /cases/{id}/predictions/latest/explanation
```

### Vista 2

```text
QUÉ CAMBIÓ DESDE LA PREDICCIÓN ANTERIOR
```

API:

```http
GET /cases/{id}/predictions/latest/change-explanation
```

No mezclar ambos conceptos.

---

# 26. Comportamiento del modal

Si:

```text
risk_change.direction = INCREASE
```

Título:

> Por qué aumentó el riesgo

Si:

```text
DECREASE
```

Título:

> Por qué disminuyó el riesgo

Si:

```text
STABLE
```

Título:

> Factores de la estimación actual

---

# 27. Factores protectores

El backend debe devolver también factores que disminuyen el riesgo.

Ejemplo:

```text
↑ Sueño interrumpido

↑ Regulación frecuente

↓ Despertar tranquilo

↓ Estado gastrointestinal normal
```

No diseñar la interfaz como si todo factor necesariamente fuera negativo.

---

# 28. No hardcodear número de factores

El frontend puede mostrar:

```text
top 3
```

pero el backend debería poder devolver más.

Por ejemplo:

```text
limit=5
```

Mostrar únicamente factores cuya contribución supere un mínimo razonable.

---

# 29. FEATURE G — Etiquetas humanas

Los nombres internos:

```text
sleep_quality
regulation
wake_state
days_since_last_dysregulation
```

no deben llegar tal cual al usuario.

Crear mapping centralizado:

```text
sleep_quality
→ Calidad del sueño

regulation
→ Regulación general

wake_state
→ Modo de despertar

days_since_last_dysregulation
→ Desregulación reciente
```

Idealmente backend devuelve:

```json
{
  "feature": "sleep_quality",
  "label": "Calidad del sueño"
}
```

El frontend no debe mantener lógica de dominio duplicada.

---

# 30. FEATURE H — Explicación generativa opcional

Después de tener resultados matemáticos:

```json
{
  "risk": 0.74,
  "changes": [...],
  "confidence": 0.82
}
```

OpenAI puede producir:

> Durante las últimas horas aumentaron principalmente las señales asociadas al sueño y a la regulación general. También existe una desregulación reciente que incrementa la estimación de riesgo.

Pero el LLM debe recibir SOLAMENTE:

- resultados calculados;
- labels;
- valores;
- contribuciones.

No puede agregar causas nuevas.

Si OpenAI está deshabilitado:

utilizar `TemplateExplanationGenerator`.

---

# 31. Datos que NO debe inventar OpenAI

Nunca permitir:

> "Esto ocurrió porque tiene hipersensibilidad auditiva."

A menos que exista información estructurada que lo soporte.

Preferir:

> "El sistema detectó una coincidencia entre señales auditivas registradas y antecedentes sensoriales disponibles."

La IA explica evidencia disponible.

No diagnostica causalidad.

---

# 32. Migraciones requeridas

Crear nuevas migraciones Alembic para:

```text
dysregulation_trigger_reports

dysregulation_trigger_tags
```

Y, si no existe:

```text
client_event_id
```

UNIQUE para nuevos eventos.

Mantener compatibilidad con los 7 eventos originales importados desde CSV.

Los eventos antiguos pueden tener:

```text
trigger_report = null
```

pero seguir mostrando:

```text
detonante_gatillante
```

del dataset original.

---

# 33. Compatibilidad con eventos originales

Al consultar historial:

### Evento nuevo

Utilizar:

```text
trigger_report.raw_text
+
trigger_tags
```

### Evento histórico importado

Utilizar:

```text
dysregulation_events.detonante_gatillante
```

y opcionalmente permitir ejecutar el mismo extractor para generar tags.

Nunca modificar el contenido original importado.

---

# 34. Backfill opcional

Crear comando:

```bash
python -m app.cli analyze-historical-triggers
```

Debe:

1. seleccionar eventos históricos sin tags;
2. analizar `detonante_gatillante`;
3. generar tags;
4. mantener texto original;
5. ser idempotente.

Debe funcionar:

```text
OPENAI_ENABLED=false
```

con keyword fallback.

---

# 35. Point-in-time

Toda feature derivada de:

```text
trigger reports
trigger tags
dysregulation events
adaptive responses
```

debe respetar:

```text
recorded_at <= cutoff
```

cuando corresponda.

El backtesting nunca debe tener acceso a una interpretación registrada posteriormente.

Agregar tests explícitos.

---

# 36. Tests requeridos — Risk Change

Crear tests para:

- comparación entre predicciones;
- riesgo aumenta;
- riesgo disminuye;
- riesgo estable;
- cambio de feature;
- factores protectores;
- modelo diferente entre predicciones;
- ausencia de predicción anterior;
- contribuciones dinámicas según caso.

---

# 37. Tests requeridos — Dysregulation History

Crear tests para:

- GET historial;
- orden DESC;
- paginación;
- filtros;
- detalle;
- caso inexistente;
- evento de otro case;
- eventos originales;
- eventos nuevos;
- estrategia;
- outcome;
- trigger report;
- tags.

---

# 38. Tests requeridos — Registro de eventos

Probar:

```text
POST dysregulation
```

y verificar:

- persistencia;
- idempotencia;
- `client_event_id`;
- texto original;
- trigger report;
- tags;
- timestamps;
- caso inexistente;
- valores inválidos;
- input vacío;
- sin OpenAI;
- error OpenAI + fallback.

Nunca devolver 500 por input inválido.

---

# 39. Tests requeridos — Leakage

Caso:

```text
evento 14:20
detonante escrito 14:35
```

Predicción:

```text
cutoff 14:30
```

NO debe ver el texto/tags.

Predicción:

```text
cutoff 15:00
```

SÍ puede utilizar el nuevo conocimiento histórico si corresponde.

Este test es obligatorio.

---

# 40. Tests requeridos — IA

Con mocks:

OpenAI devuelve tags válidos.

OpenAI devuelve tag desconocido.

OpenAI devuelve JSON inválido.

OpenAI timeout.

OpenAI rate limit.

En todos los errores:

```text
fallback local
```

El registro del evento debe seguir funcionando.

---

# 41. Endpoint resumen recomendado para frontend

Para simplificar integración podría agregarse:

```http
GET /cases/{case_id}/prediction-dashboard
```

No reemplaza endpoints especializados.

Agrupa:

```json
{
  "prediction": {...},

  "current_explanation": {...},

  "risk_change": {...},

  "confidence": {...},

  "adaptive_question": {...},

  "preventive_support": {...},

  "recent_dysregulations": [...]
}
```

Esto reduce el número de requests necesarios para renderizar la ficha principal.

Debe reutilizar servicios existentes.

No duplicar lógica.

---

# 42. Orden de implementación

Implementar en este orden:

1. `GET /dysregulations`.
2. `GET /dysregulations/{event_id}`.
3. `POST /dysregulations`.
4. tabla `dysregulation_trigger_reports`.
5. tabla `dysregulation_trigger_tags`.
6. `KeywordTriggerAnalyzer`.
7. `OpenAITriggerAnalyzer`.
8. persistencia de tags.
9. `RiskChangeExplanationService`.
10. endpoint `change-explanation`.
11. integración de tags históricos con `StrategyService`.
12. features históricas mínimas.
13. endpoint agregado para dashboard si realmente lo requiere frontend.
14. tests E2E.
15. QA HTTP real.

---

# 43. No modificar

No reescribir sin necesidad:

```text
LogisticRiskModel

ConfidenceService

AdaptiveQuestionService

SyntheticDataGenerator

PredictionExplanationService

backtesting
```

Extenderlos solo cuando sea necesario.

El sistema actualmente funcional debe permanecer estable.

---

# 44. Definition of Done

La feature se considera terminada solo si:

- Los factores del riesgo actual son dinámicos.
- Diferencia correctamente "riesgo actual" de "cambio de riesgo".
- Puede comparar predicción actual/anterior.
- El frontend no tiene factores hardcodeados.
- Se puede registrar una nueva desregulación.
- El texto libre original queda persistido.
- El texto puede ser analizado por IA.
- Los tags estructurados quedan persistidos.
- Funciona sin OpenAI.
- OpenAI tiene fallback.
- Los tags no contaminan predicciones pasadas.
- Los tags pueden enriquecer historial futuro.
- Existe historial dedicado de desregulaciones.
- Existe detalle de un evento.
- StrategyService puede reutilizar nueva evidencia.
- Se conservan los eventos originales.
- Los endpoints son idempotentes cuando corresponde.
- Inputs inválidos no producen 500.
- Los tests anteriores siguen pasando.
- Los nuevos tests pasan.
- Se realizó QA HTTP real contra Uvicorn y PostgreSQL.

---

# 45. Entrega esperada

Al finalizar generar:

```text
FEATURE_HANDOFF_REPORT.md
```

Debe contener:

## Cambios de base de datos

Migraciones nuevas.

## Endpoints

Método, URL, request y response real.

## Servicios

Servicios agregados/modificados.

## OpenAI

Qué utiliza IA y qué no.

## Point-in-time

Cómo se previno leakage.

## Tests

Cantidad total y resultados.

## Ejemplo 1

Niño A — factores actuales.

## Ejemplo 2

Niño B — factores distintos.

## Ejemplo 3

Predicción anterior vs actual y explicación del cambio.

## Ejemplo 4

Registro de desregulación con texto libre → tags.

## Ejemplo 5

Historial de desregulaciones.

## Limitaciones

Problemas pendientes o decisiones no resueltas.

No declarar la feature completa hasta realizar un flujo E2E:

Frontend/API conceptual
→ POST evento
→ PostgreSQL
→ análisis
→ tags
→ GET historial
→ evento visible

y:

predicción anterior
→ nueva información
→ nueva predicción
→ GET change-explanation
→ factores dinámicos.