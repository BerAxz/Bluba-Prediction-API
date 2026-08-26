# Implementación de recomendaciones 3, 4, 5, 7 y 8

Fecha de ejecución: 2026-08-26
Rama: `feature/dysregulation-endpoints`
Modelo generado: `logistic-risk-v4-statistical`

Este documento complementa, sin reemplazar ni modificar, los reportes anteriores:

- `PREVENTION_MODEL_ITERATION_TEST_REPORT.md`
- `LONGITUDINAL_PREVENTION_MODEL_6_MONTH_TEST_REPORT.md`

## Resultado ejecutivo

Se implementaron el umbral sensible al costo clínico, la calibración reservada por niño, métricas segmentadas, una auditoría de preparación de datos reales, registro de intervenciones/resultados y una estimación estadística aproximada de confianza para historias de 1 mes a más de 3 años.

La implementación funciona técnicamente y las 48 pruebas automatizadas pasan. Sin embargo, los datos reales disponibles no son suficientes para habilitar una calibración o un umbral clínicamente fiable: existen 4 casos, 6 etiquetas positivas y una mediana de 30,5 días de historia. El sistema lo detecta y aplica un fallback explícito; no presenta esos cálculos como validados.

## 3. Umbral según costo de falsos positivos y falsos negativos

El entrenamiento puede optimizar el umbral minimizando:

```text
costo = falsos_negativos × costo_FN + falsos_positivos × costo_FP
```

La configuración actual asigna `costo_FN=5` y `costo_FP=1`. Los valores son configurables mediante variables de entorno.

El umbral se aprende únicamente con los casos reservados. Requiere al menos 10 positivos y 20 negativos en ese conjunto. Si no alcanza esos mínimos:

- usa el umbral conservador de respaldo `0.5`;
- devuelve `reliable=false`;
- informa `reason=INSUFFICIENT_HELD_OUT_LABELS`;
- no presenta sensibilidad o especificidad inestables como decisión clínica.

Resultado real actual: el conjunto reservado contiene 1 positivo y 25 negativos, por lo que el umbral optimizado queda correctamente deshabilitado.

## 4. Calibración de probabilidades con datos reservados

La división se realiza por niño, no por fila. El 25 % de los casos se reserva y se comprobó `overlap=0` entre desarrollo y calibración.

Cuando hay suficientes etiquetas se aplica calibración de Platt sobre los logits del modelo. Con datos insuficientes, la probabilidad permanece sin calibrar. Esto evita el problema observado durante la revisión: con un único positivo reservado, una calibración sin salvaguarda podía invertir artificialmente el ranking.

Resultado real actual:

| Campo | Resultado |
|---|---:|
| Casos de desarrollo | 3 |
| Casos de calibración | 1 |
| Solapamiento | 0 |
| Positivos reservados | 1 |
| Negativos reservados | 25 |
| Calibración aplicada | No |
| Motivo | `INSUFFICIENT_HELD_OUT_LABELS` |

## 5. Métricas por niño, trayectoria y cobertura

El backtesting walk-forward ahora publica:

- `metrics`: resultado global;
- `metrics_by_case`: resultado por niño;
- `metrics_by_trajectory`: trayectoria sintética configurada;
- `metrics_by_coverage`: `COMPLETE`, `MEDIUM`, `SPARSE` o `VERY_SPARSE`;
- cobertura de evaluación con el denominador completo de cada segmento.

La validación cruzada del entrenamiento también usa grupos por niño mediante `StratifiedGroupKFold`; el solapamiento observado fue cero.

### Backtesting real actual

| Métrica | Valor |
|---|---:|
| Ejemplos evaluados | 80 de 86 |
| Positivos evaluados | 5 |
| Cobertura | 0,930 |
| Sensibilidad | 0,200 |
| Especificidad | 0,960 |
| Precisión | 0,250 |
| ROC AUC | 0,344 |
| Confianza media | 0,545 |

Estos valores no demuestran capacidad preventiva. En particular, el AUC y la sensibilidad muestran que el modelo real actual todavía no discrimina adecuadamente los eventos.

En la validación cruzada agrupada, el AUC con tags fue `0,656` y sin tags `0,767`. Con solo 6 positivos, esta diferencia no es estable, pero por ahora no existe evidencia de que los tags mejoren el modelo.

## 7. Más casos reales y revisión de etiquetas

No se fabricaron registros reales. Se añadió una auditoría reproducible:

```bash
python -m app.cli audit-training-data --source REAL
```

La auditoría revisa casos, positivos, extensión longitudinal, concentración de etiquetas, cobertura por campo y eventos sin observación diaria correspondiente.

Resultado actual:

| Control | Observado | Mínimo operativo |
|---|---:|---:|
| Casos reales | 4 | 30 |
| Etiquetas positivas | 6 | 100 |
| Casos con positivos | 4 | 15 |
| Mediana de historia | 30,5 días | 90 días |
| Eventos sin observación diaria | 1 | 0 deseable |

Los mínimos son puertas operativas configuradas para impedir conclusiones con muestras extremadamente pequeñas; no constituyen por sí solos validación clínica ni cálculo formal de potencia estadística.

Acciones de datos todavía necesarias:

1. incorporar más niños reales y seguimiento longitudinal;
2. revisar el evento sin observación diaria asociada;
3. acordar con especialistas la definición de etiqueta D+1;
4. revisar falsos negativos por niño y por contexto;
5. repetir calibración y elección de umbral solo después de superar la auditoría.

## 8. Intervenciones y resultados

Se creó la tabla `intervention_records` y los endpoints:

- `POST /cases/{case_id}/interventions`;
- `GET /cases/{case_id}/interventions`;
- `PATCH /cases/{case_id}/interventions/{intervention_id}/outcome`;
- `GET /cases/{case_id}/interventions/effectiveness`.

Una intervención puede vincularse con la predicción que la motivó, registra adherencia y posteriormente un resultado. Los identificadores de cliente son idempotentes y el primer resultado queda inmutable.

El endpoint de efectividad entrega únicamente tasas descriptivas y siempre declara:

```json
{
  "causal_effect_estimated": false,
  "reason": "DESCRIPTIVE_ONLY_NO_CONTROL_GROUP"
}
```

Para estimar prevención causal harán falta una ventana de seguimiento acordada, suficientes resultados completos, comparadores válidos y control de factores de confusión.

## Estimación estadística de confianza longitudinal

### Tamaño muestral efectivo

Cada observación aporta según su completitud, tipo y antigüedad:

```text
peso_temporal = exp(-ln(2) × antigüedad_días / 180)
ESS = suma(cobertura × peso_temporal)
profundidad = 1 - exp(-ESS / 90)
```

Los seguimientos diarios pesan hasta `1,0`; sesiones `0,5`; eventos `0,75`; respuestas adaptativas `0,25`. La vida media de 180 días hace que la información antigua siga aportando, pero cada vez menos.

### Incertidumbre del modelo y del historial

Se entrenan 20 réplicas bootstrap remuestreando niños completos. Para una predicción se combina la varianza entre réplicas con:

```text
varianza_evidencia = max(p × (1-p), 0.01) / max(ESS, 2)
intervalo_95 ≈ p ± 1.96 × sqrt(varianza_bootstrap + varianza_evidencia)
```

El resultado se limita al rango `[0,1]`. Si un modelo no contiene réplicas bootstrap, `model_stability=0`; la ausencia de estimación ya no se interpreta como estabilidad perfecta.

La confianza final es:

```text
0.35 × cobertura
+ 0.20 × recencia
+ 0.15 × profundidad longitudinal
+ 0.30 × estabilidad bootstrap
```

### Prueba controlada por horizonte

Se mantuvieron constantes el estado actual, el modelo y la completitud; solo cambió la longitud de historia. El script reproducible es `scripts/statistical_confidence_horizons.py`.

| Historia | ESS | Profundidad | Confianza | Ancho intervalo 95 % |
|---:|---:|---:|---:|---:|
| 30 días | 28,387 | 0,271 | 0,689 | 0,158 |
| 90 días | 76,207 | 0,571 | 0,734 | 0,112 |
| 365 días | 196,380 | 0,887 | 0,782 | 0,070 |
| 1095 días | 256,348 | 0,942 | 0,790 | 0,061 |
| 1460 días | 259,244 | 0,944 | 0,790 | 0,061 |

El comportamiento es deliberadamente asintótico: pasar de 1 a 12 meses agrega mucha evidencia efectiva; pasar de 3 a 4 años agrega poco si los datos adicionales son antiguos. La completitud y recencia pueden hacer que una historia larga tenga menor confianza que una historia corta de mejor calidad.

Este intervalo es una aproximación de ingeniería útil para comparar evidencia y estabilidad. No es todavía un intervalo clínicamente calibrado, un intervalo conformal con garantía de cobertura ni la probabilidad de que la predicción sea correcta.

## Cambios técnicos y verificación

- Migración aplicada: `0007_statistical_eval (head)`.
- Contrato manual: `openapi.yaml`, válido como OpenAPI 3.0.3.
- Rutas documentadas: 22 de 22 rutas generadas por FastAPI.
- Suite completa: `48 passed` en 71,83 segundos.
- OpenAI deshabilitado durante pruebas; consumo adicional de IA: USD 0.

Advertencias no bloqueantes: la suite registra avisos de deprecación de `Starlette TestClient/httpx` y `joblib/NumPy`; no hubo fallos funcionales.
