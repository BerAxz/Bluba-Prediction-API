# Informe de pruebas multiusuario e iteración preventiva

Fecha de ejecución: 2026-08-26
Rama: `feature/dysregulation-endpoints`
Modelo evaluado: `logistic-risk-v3-tags-quality`

## Resumen ejecutivo

El sistema **aprueba la validación funcional** del ciclo de prevención: genera y persiste predicciones independientes para distintos casos, respeta los cortes temporales, actualiza el historial de tags, calcula confidence y wallet, produce explicaciones y compara iteraciones.

El sistema **todavía no aprueba una validación de eficacia predictiva o clínica**. En estos escenarios, la dirección global del riesgo predicho coincidió con la trayectoria sintética en 1 de 4 casos. La validación cruzada obtuvo ROC-AUC `0.474456` con tags, valor cercano al azar. Por lo tanto, estos resultados comprueban que la infraestructura funciona, pero no que el modelo pueda prevenir desregulaciones de manera confiable.

## Objetivo

Probar el funcionamiento iterativo con varios usuarios simulados y verificar:

- aislamiento de predicciones entre casos;
- tres iteraciones temporales por usuario;
- probabilidades y confidence dentro de rango;
- consistencia de `wallet_score`;
- persistencia de predicciones y explicaciones;
- comparación entre predicciones consecutivas;
- acumulación point-in-time de tags;
- recomendación de preguntas adaptativas cuando faltan datos;
- recuperación de estrategias usadas en eventos similares;
- correspondencia exploratoria entre la trayectoria de riesgo simulada y el riesgo estimado.

## Configuración reproducible

| Parámetro | Valor |
|---|---:|
| Semilla | `84` |
| Casos sintéticos generados | `16` |
| Días por caso | `30` |
| Casos seleccionados | `4` |
| Iteraciones por caso | `3` |
| Predicciones evaluadas | `12` |
| Ejemplos de entrenamiento | `464` |
| Ejemplos positivos | `66` |
| OpenAI | Deshabilitado |
| Costo de IA de la prueba | `$0.00` |

El modelo y sus artefactos se generaron en un directorio temporal. Los casos sintéticos y sus predicciones se eliminaron al finalizar la ejecución.

## Comprobaciones funcionales

| Comprobación | Resultado |
|---|---|
| 12 predicciones creadas y persistidas | PASS |
| Probabilidades dentro de `[0, 1]` | PASS |
| Confidence dentro de `[0, 1]` | PASS |
| `wallet_score = round(100 * (1 - risk_probability))` | PASS |
| Comparación disponible entre iteraciones | PASS |
| Todas las predicciones tienen factores explicativos | PASS |
| Contadores de tags no retroceden con el tiempo | PASS |
| Casos sintéticos eliminados al terminar | PASS |

## Resultados por usuario

### Usuario SYN-00002 — recuperación

| Iteración | Cutoff | Riesgo simulado | Riesgo predicho | Nivel | Confidence | Faltantes | Wallet |
|---:|---|---:|---:|---|---:|---:|---:|
| 1 | 2026-01-13 | 0.5991 | 0.1294 | LOW | 0.543951 | 5 | 87 |
| 2 | 2026-01-23 | 0.4376 | 0.2517 | LOW | 0.833072 | 1 | 75 |
| 3 | 2026-02-02 | 0.2858 | 0.4505 | MODERATE | 0.914630 | 0 | 55 |

- Trayectoria simulada: disminuye.
- Dirección estimada: aumenta.
- Coincidencia global: **NO**.
- La confidence aumentó al mejorar la cobertura, pero el riesgo se movió en dirección contraria a la recuperación simulada.
- No se encontraron eventos suficientemente similares para recomendar una estrategia.

### Usuario SYN-00003 — detonante repentino

| Iteración | Cutoff | Riesgo simulado | Riesgo predicho | Nivel | Confidence | Ruido/Auditivo | Wallet |
|---:|---|---:|---:|---|---:|---:|---:|
| 1 | 2026-01-11 | 0.1073 | 0.2978 | LOW | 0.620020 | 0 / 0 | 70 |
| 2 | 2026-01-21 | 0.3448 | 0.4271 | MODERATE | 0.916329 | 2 / 2 | 57 |
| 3 | 2026-01-31 | 0.1510 | 0.1407 | LOW | 0.913434 | 2 / 2 | 86 |

- El modelo detectó el aumento intermedio y luego la reducción del riesgo.
- Los contadores `NOISE` y `AUDITORY` pasaron de 0 a 2 sin utilizar información futura.
- El principal factor final fue `historical_trigger_auditory_count`.
- Se encontró un evento similar y una estrategia histórica.
- La forma temporal del pico fue coherente, aunque la comparación entre primera y última iteración no coincidió exactamente con la dirección residual del riesgo simulado.

### Usuario SYN-00004 — carga progresiva

| Iteración | Cutoff | Riesgo simulado | Riesgo predicho | Nivel | Confidence | Eventos similares | Wallet |
|---:|---|---:|---:|---|---:|---:|---:|
| 1 | 2026-03-08 | 0.4512 | 0.6321 | MODERATE | 0.843610 | — | 37 |
| 2 | 2026-03-18 | 0.6660 | 0.5225 | MODERATE | 0.896668 | — | 48 |
| 3 | 2026-03-28 | 0.9107 | 0.4387 | MODERATE | 0.895763 | 8 | 56 |

- Trayectoria simulada: aumenta fuertemente.
- Dirección estimada: disminuye.
- Coincidencia global: **NO**.
- Este es el fallo más relevante: el modelo no elevó el riesgo ante una carga progresiva y no alcanzó nivel `HIGH`.
- Se recuperó una estrategia histórica basada en ocho eventos similares, pero esto no corrige el error de estimación.

### Usuario SYN-00010 — trayectoria estable con datos escasos

| Iteración | Cutoff | Riesgo simulado | Riesgo predicho | Nivel | Confidence | Faltantes | Wallet |
|---:|---|---:|---:|---|---:|---:|---:|
| 1 | 2026-02-26 | 0.2336 | 0.0415 | LOW | 0.414990 | 8 | 96 |
| 2 | 2026-03-08 | 0.2384 | 0.0678 | LOW | 0.397638 | 9 | 93 |
| 3 | 2026-03-18 | 0.2537 | 0.1511 | LOW | 0.572100 | 6 | 85 |

- La dirección global coincidió: aumento leve.
- La confidence permaneció comparativamente baja por la falta de información.
- El sistema recomendó preguntar por `wake_state`, confirmando que el flujo adaptativo detecta el dato de mayor valor informativo.
- El modelo subestimó el nivel absoluto del riesgo sintético en las tres iteraciones.

## Evaluación del modelo con y sin tags

Validación cruzada estratificada de tres folds:

| Variante | ROC-AUC | Accuracy |
|---|---:|---:|
| Con tags | 0.474456 | 0.627155 |
| Sin tags | 0.479138 | 0.603448 |

Los tags aumentaron la accuracy, pero no el ROC-AUC. En esta muestra no existe evidencia de que mejoren la capacidad de ordenar correctamente casos positivos frente a negativos. La accuracy debe interpretarse con cautela porque solo 66 de 464 ejemplos (`14.22%`) son positivos.

## Qué está funcionando

- El contrato point-in-time evita que tags futuros aparezcan en predicciones anteriores.
- La confidence responde a cobertura, recencia e historial; no se confunde con la probabilidad de riesgo.
- Cada predicción queda asociada al caso correcto y puede compararse con la anterior.
- Las explicaciones se generan a partir de coeficientes del modelo.
- El sistema solicita información adicional en el caso con datos escasos.
- Las estrategias provienen literalmente del historial del mismo caso.
- Las pruebas no dependen de OpenAI y no consumen créditos externos.

## Qué no está demostrado

- No se ha demostrado prevención clínica.
- No se ha demostrado causalidad entre un tag y una desregulación.
- No se ha demostrado que una estrategia reduzca el riesgo futuro.
- No existe una etiqueta de resultado de intervención que permita medir eficacia preventiva.
- La dirección del riesgo no fue consistente en recuperación y carga progresiva.
- Las probabilidades todavía no están calibradas clínicamente.

## Conclusión

**Estado funcional: APROBADO.** El ciclo técnico multiusuario funciona y conserva trazabilidad temporal.

**Estado predictivo: REQUIERE OTRA ITERACIÓN.** El comportamiento observado no permite usar el modelo como garantía de prevención. El caso de carga progresiva y el ROC-AUC inferior a 0.5 son señales suficientes para impedir una afirmación de eficacia.

## Siguientes mejoras recomendadas

1. Separar entrenamiento, validación y prueba por caso para evitar que días del mismo usuario aparezcan en ambos conjuntos.
2. Aumentar los eventos positivos reales y revisar manualmente sus etiquetas.
3. Incorporar ventanas recientes de tags, no solo contadores históricos acumulados.
4. Añadir features de pendiente para sueño, regulación y frecuencia de eventos.
5. Calibrar probabilidades y seleccionar umbrales según sensibilidad requerida.
6. Ejecutar ablación de cada grupo de features y retirar señales que no aporten ROC-AUC.
7. Registrar intervención, adherencia y resultado posterior para evaluar prevención real.
8. No promover el modelo a uso clínico mientras `clinical_validation=false`.

## Reproducción

Con PostgreSQL y las migraciones disponibles:

```bash
python -m scripts.prevention_scenarios
python -m pytest tests/test_prevention_multiuser_iterations.py -q
```

El script exige que no existan casos sintéticos previos, usa la semilla `84`, deshabilita OpenAI y limpia los datos temporales en un bloque `finally`.
