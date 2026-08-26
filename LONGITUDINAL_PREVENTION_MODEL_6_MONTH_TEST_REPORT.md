# Informe longitudinal del modelo de prevención — 6 meses

Fecha de ejecución: 2026-08-26
Rama: `feature/dysregulation-endpoints`
Modelo evaluado: `logistic-risk-v3-tags-quality-longitudinal-eval`

> Este documento es una prueba adicional. No reemplaza ni modifica `PREVENTION_MODEL_ITERATION_TEST_REPORT.md`.

## Resumen ejecutivo

Se evaluó el comportamiento del sistema con seis meses de información por niño. Se generaron 32 niños sintéticos: 24 se utilizaron exclusivamente para entrenamiento y 8 exclusivamente para evaluación. No existe superposición de niños entre ambos grupos.

Sobre 1.432 predicciones de niños no vistos, el modelo con tags obtuvo ROC-AUC `0.635636` y sensibilidad `0.643564`. Este resultado es mejor que la prueba corta anterior y muestra que un historial más amplio aporta señal predictiva. Sin embargo, la precisión fue `0.181311` y se produjeron 587 falsos positivos, por lo que el modelo todavía no debe presentarse como prevención clínica confiable.

## Diseño de la prueba

| Parámetro | Valor |
|---|---:|
| Semilla | `184` |
| Historial por niño | `180 días` |
| Meses observados | `6` |
| Niños generados | `32` |
| Niños de entrenamiento | `24` |
| Niños held-out de evaluación | `8` |
| Superposición entrenamiento/evaluación | `0` |
| Niños seleccionados para seguimiento mensual | `4` |
| Iteraciones por niño seleccionado | `6` |
| Predicciones mensuales persistidas | `24` |
| Ejemplos de entrenamiento | `4.296` |
| Positivos de entrenamiento | `473` |
| Ejemplos held-out | `1.432` |
| Positivos held-out | `202` |
| OpenAI | Deshabilitado |
| Costo de IA | `$0.00` |

La separación se realizó por niño, no por filas aleatorias. Esto evita que días del mismo niño aparezcan simultáneamente en entrenamiento y evaluación.

## Validaciones funcionales

| Comprobación | Resultado |
|---|---|
| Niños de entrenamiento y evaluación disjuntos | PASS |
| 24 predicciones mensuales creadas y persistidas | PASS |
| Probabilidades dentro de `[0, 1]` | PASS |
| Confidence dentro de `[0, 1]` | PASS |
| Profundidad de historial aumenta con los meses | PASS |
| Todas las predicciones tienen explicaciones | PASS |
| Tags acumulados respetan point-in-time | PASS |
| Datos sintéticos eliminados al finalizar | PASS |

## Métricas en niños no vistos

| Métrica | Con tags | Sin tags |
|---|---:|---:|
| Ejemplos | 1.432 | 1.432 |
| Positivos | 202 | 202 |
| Tasa positiva | 0.141061 | 0.141061 |
| ROC-AUC | 0.635636 | 0.639749 |
| Accuracy | 0.539804 | 0.530028 |
| Sensibilidad | 0.643564 | 0.693069 |
| Especificidad | 0.522764 | 0.503252 |
| Precisión | 0.181311 | 0.186418 |
| Brier score | 0.245993 | 0.248781 |

Matriz de confusión con tags y umbral `0.5`:

| | Evento real: no | Evento real: sí |
|---|---:|---:|
| Predicción negativa | TN = 643 | FN = 72 |
| Predicción positiva | FP = 587 | TP = 130 |

### Interpretación de tags

Los tags mejoraron ligeramente accuracy, especificidad y Brier score, pero redujeron ROC-AUC, sensibilidad y precisión. No existe evidencia suficiente para afirmar que los contadores acumulados de tags mejoren el modelo. Deben probarse ventanas recientes y recencia del detonante antes de mantenerlos como están.

## Seguimiento mensual de cuatro niños

### SYN-00025 — carga progresiva

| Mes | Riesgo simulado | Riesgo predicho | Nivel | Confidence | History depth | Ruido/Auditivo |
|---:|---:|---:|---|---:|---:|---:|
| 1 | 0.2341 | 0.3593 | MODERATE | 0.574946 | 0.68 | 0 / 0 |
| 2 | 0.3860 | 0.6095 | MODERATE | 0.951290 | 0.74 | 2 / 2 |
| 3 | 0.6046 | 0.6073 | MODERATE | 0.927601 | 0.96 | 9 / 9 |
| 4 | 0.7107 | 0.4847 | MODERATE | 0.944035 | 1.00 | 15 / 15 |
| 5 | 0.8144 | 0.5898 | MODERATE | 0.872547 | 1.00 | 20 / 20 |
| 6 | 0.9028 | 0.2289 | LOW | 0.941314 | 1.00 | 25 / 25 |

- Trayectoria simulada: aumenta.
- Dirección estimada entre mes 1 y 6: disminuye.
- Coincidencia: **NO**.
- El modelo respondió durante los meses 2 y 3, pero falló al final, cuando el riesgo simulado era máximo.
- La confidence alta no significó que la predicción fuera correcta.
- El principal factor final fue `historical_trigger_auditory_count`.
- Se encontraron 24 eventos similares y una estrategia histórica.

### SYN-00026 — detonante repentino con datos escasos

| Mes | Riesgo simulado | Riesgo predicho | Nivel | Confidence | History depth | Faltantes |
|---:|---:|---:|---|---:|---:|---:|
| 1 | 0.1243 | 0.2139 | LOW | 0.459856 | 0.66 | 7 |
| 2 | 0.0852 | 0.4369 | MODERATE | 0.568426 | 0.68 | 5 |
| 3 | 0.1286 | 0.3453 | LOW | 0.527207 | 0.74 | 5 |
| 4 | 0.2167 | 0.4069 | MODERATE | 0.808324 | 0.88 | 3 |
| 5 | 0.1559 | 0.2605 | LOW | 0.750877 | 0.90 | 5 |
| 6 | 0.1243 | 0.4892 | MODERATE | 0.747621 | 0.90 | 4 |

- Trayectoria global simulada: estable.
- Dirección estimada: aumenta.
- Coincidencia: **NO**.
- El historial mejoró confidence, pero la falta de datos recientes siguió produciendo variación.
- El sistema solicitó actualizar `gastrointestinal`.
- Se encontraron cuatro eventos similares y una estrategia histórica.

### SYN-00028 — estable con datos completos

| Mes | Riesgo simulado | Riesgo predicho | Nivel | Confidence | History depth |
|---:|---:|---:|---|---:|---:|
| 1 | 0.3239 | 0.4142 | MODERATE | 0.830603 | 0.72 |
| 2 | 0.4105 | 0.5503 | MODERATE | 0.916679 | 0.94 |
| 3 | 0.4171 | 0.6579 | HIGH | 0.896571 | 1.00 |
| 4 | 0.3661 | 0.6312 | MODERATE | 0.938246 | 1.00 |
| 5 | 0.3813 | 0.6955 | HIGH | 0.899358 | 1.00 |
| 6 | 0.4336 | 0.5247 | MODERATE | 0.948095 | 1.00 |

- La dirección global coincidió: aumento leve.
- El modelo sobreestimó el riesgo y generó alertas `HIGH` en los meses 3 y 5.
- No se requirió pregunta adaptativa al final.
- Se encontraron 25 eventos similares y una estrategia histórica.

### SYN-00030 — recuperación con datos completos

| Mes | Riesgo simulado | Riesgo predicho | Nivel | Confidence | History depth |
|---:|---:|---:|---|---:|---:|
| 1 | 0.8612 | 0.4800 | MODERATE | 0.917215 | 0.78 |
| 2 | 0.7883 | 0.2851 | LOW | 0.901053 | 0.98 |
| 3 | 0.6786 | 0.4075 | MODERATE | 0.911896 | 1.00 |
| 4 | 0.5718 | 0.4952 | MODERATE | 0.907470 | 1.00 |
| 5 | 0.4756 | 0.4717 | MODERATE | 0.901967 | 1.00 |
| 6 | 0.3769 | 0.3622 | MODERATE | 0.857890 | 1.00 |

- Trayectoria simulada: disminuye.
- Dirección estimada: disminuye.
- Coincidencia: **SÍ**.
- El modelo capturó la recuperación global, aunque subestimó el riesgo alto inicial.
- El sistema solicitó actualizar `regulation` por información reciente faltante.
- Se encontraron 29 eventos similares y una estrategia histórica.

## Efecto de disponer de meses de estudio

El historial prolongado produjo mejoras observables:

- `history_depth` aumentó en los cuatro niños y llegó a `1.0` en los casos con datos completos.
- La confidence generalmente aumentó cuando mejoraron cobertura e historial.
- Hubo suficientes eventos previos para recuperar estrategias en los cuatro casos.
- El modelo generalizó a niños no incluidos en el entrenamiento con ROC-AUC superior a `0.63`.
- Las preguntas adaptativas siguieron siendo útiles cuando faltaban datos recientes, incluso con seis meses de historia.

También reveló limitaciones nuevas:

- Acumular más historia no garantiza que la predicción actual sea correcta.
- `history_depth` se satura y deja de diferenciar entre cuatro y seis meses.
- Los contadores acumulados pueden dominar explicaciones aunque el evento relevante sea antiguo.
- La precision baja implica que muchas alertas no corresponden a un evento del día siguiente.
- Confidence mide calidad de información, no certeza de que el riesgo estimado sea correcto.

## Comparación con la prueba corta anterior

| Aspecto | Prueba corta | Prueba longitudinal |
|---|---:|---:|
| Días por niño | 30 | 180 |
| Ejemplos evaluados | 12 iteraciones funcionales | 1.432 ejemplos held-out |
| Separación por niño | No | Sí |
| ROC-AUC con tags | 0.474456 | 0.635636 |
| Direcciones seleccionadas correctas | 1 de 4 | 2 de 4 |

La prueba longitudinal es más exigente y más representativa porque evalúa niños no vistos. El rendimiento mejoró, pero todavía hay errores graves en carga progresiva y demasiados falsos positivos.

## Conclusión

**Funcionamiento longitudinal: APROBADO.** El sistema procesa seis meses de información, mantiene aislamiento por niño, aumenta la profundidad histórica, conserva point-in-time y genera explicaciones, preguntas y estrategias.

**Capacidad predictiva: PROMETEDORA PERO INSUFICIENTE.** ROC-AUC `0.635636` demuestra una señal superior al azar en niños no vistos, pero precision `0.181311`, 587 falsos positivos y el fallo del caso de carga progresiva impiden considerarlo listo para prevención clínica.

## Recomendaciones para la siguiente iteración

1. Reemplazar contadores acumulados por ventanas de 7, 30 y 90 días.
2. Añadir `days_since_last_similar_trigger` y frecuencia reciente por tag.
3. Ajustar el umbral según el costo clínico de falsos negativos y falsos positivos.
4. Calibrar probabilidades usando un conjunto held-out separado.
5. Medir métricas por niño, trayectoria y nivel de cobertura.
6. Evitar que `history_depth` se sature demasiado pronto.
7. Entrenar con más casos reales longitudinales y revisar etiquetas positivas.
8. Registrar intervenciones y resultados posteriores antes de afirmar prevención.

## Reproducción

```bash
python -m scripts.longitudinal_prevention_scenarios
python -m pytest tests/test_prevention_longitudinal_months.py -q
```

La ejecución usa OpenAI deshabilitado, artefactos temporales y limpieza automática de todos los casos sintéticos.
