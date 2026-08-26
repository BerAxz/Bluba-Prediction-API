# Iteraciones multisemilla anuales del modelo preventivo

Fecha: 2026-08-26
Rama: `feature/dysregulation-endpoints`
Modelo evaluado: arquitectura `logistic-risk-v4-statistical`

Este reporte es adicional. No reemplaza ni modifica los reportes de iteraciones anteriores.

## Resumen ejecutivo

Se ejecutaron tres iteraciones independientes de un año, con 48 niños sintéticos por semilla. En total se generaron 144 niños, 52.560 seguimientos diarios, 6.342 eventos y 5.607 sesiones profesionales.

Cada iteración separó por niño:

- 30 niños para desarrollo;
- 9 niños para calibración y selección de umbral;
- 9 niños para prueba final;
- cero niños compartidos entre conjuntos.

La calibración mejoró de forma consistente el error probabilístico, pero la discriminación continúa siendo moderada y la sensibilidad del umbral seleccionado es insuficiente para afirmar prevención. El sistema funciona longitudinal y estadísticamente; el modelo todavía no está listo para uso clínico.

## Configuración

| Parámetro | Valor |
|---|---:|
| Semillas | `271`, `389`, `577` |
| Casos por semilla | 48 |
| Días por caso | 365 |
| Casos totales | 144 |
| Seguimientos diarios | 52.560 |
| Ejemplos de desarrollo | 32.760 |
| Ejemplos de calibración | 9.828 |
| Ejemplos de prueba | 9.828 |
| Bootstraps de modelo | 20 por semilla, 60 total |
| Bootstraps de evaluación | 200 por semilla, 600 total |
| Costo falso negativo | 5 |
| Costo falso positivo | 1 |
| OpenAI | Deshabilitado |
| Consumo de IA | USD 0,00 |

## Resultado agregado en niños no vistos

Las métricas corresponden al modelo calibrado y al umbral elegido con el conjunto de calibración.

| Métrica | Media | Mínimo | Máximo |
|---|---:|---:|---:|
| ROC AUC | 0,6008 | 0,5821 | 0,6168 |
| Brier score | 0,0984 | 0,0888 | 0,1107 |
| Error de calibración esperado | 0,0146 | 0,0076 | 0,0240 |
| Sensibilidad | 0,2585 | 0,1366 | 0,3365 |
| Especificidad | 0,8095 | 0,7726 | 0,8764 |
| Precisión | 0,1432 | 0,1076 | 0,1795 |

El AUC supera el azar en las tres semillas, pero permanece lejos de un desempeño suficiente para intervención preventiva autónoma. La baja precisión implica numerosas alertas sin evento D+1, y la sensibilidad media indica que aproximadamente tres de cada cuatro eventos no serían alertados con los umbrales evaluados.

## Calibración

| Semilla | Positivos calibración | Pendiente Platt | Brier sin calibrar | Brier calibrado |
|---:|---:|---:|---:|---:|
| 271 | 345 | 0,7459 | 0,2295 | 0,0916 |
| 389 | 407 | 0,4532 | 0,2697 | 0,1076 |
| 577 | 427 | 0,6250 | 0,2570 | 0,1117 |

Las tres pendientes fueron positivas y la calibración redujo claramente el Brier. En prueba, el Brier medio pasó de `0,2501` sin calibrar a `0,0984` calibrado. El ECE medio pasó de `0,3688` a `0,0146`.

Platt es una transformación monótona y por ello no mejora el AUC: corrige la escala de probabilidades, no el orden relativo de los casos.

## Evaluación del umbral clínico

Los umbrales seleccionados fueron `0,1374`, `0,1597` y `0,1499`. El umbral fijo `0,5`, después de calibrar, produjo sensibilidad cero en las tres semillas porque ninguna probabilidad alcanzó ese valor.

| Semilla | Umbral | Sensibilidad | Especificidad | Costo prueba umbral | Costo prueba con 0,5 |
|---:|---:|---:|---:|---:|---:|
| 271 | 0,1374 | 0,3023 | 0,7796 | 1.879 | 1.770 |
| 389 | 0,1597 | 0,1366 | 0,8764 | 1.755 | 1.610 |
| 577 | 0,1499 | 0,3365 | 0,7726 | 2.049 | 2.110 |

El umbral por costo mejoró frente a `0,5` solo en la semilla 577. En las otras dos semillas, la ganancia observada en calibración no se trasladó a niños no vistos.

Esto no significa que `0,5` sea clínicamente mejor: ese umbral no emitió ninguna alerta. Significa que una relación de costo `FN:FP = 5:1`, combinada con una prevalencia cercana al 10 %, puede favorecer matemáticamente no alertar. Antes de cambiar el valor se requiere definir una sensibilidad mínima y el costo clínico aceptable de alertas innecesarias.

## Intervalos bootstrap por niño

| Semilla | Intervalo 95 % AUC | Intervalo 95 % sensibilidad | Intervalo 95 % especificidad |
|---:|---:|---:|---:|
| 271 | 0,5287–0,7114 | 0,1068–0,4860 | 0,6053–0,9062 |
| 389 | 0,5289–0,6194 | 0,0680–0,1948 | 0,7854–0,9474 |
| 577 | 0,5502–0,6380 | 0,2173–0,4453 | 0,6626–0,8652 |

Los intervalos se obtuvieron remuestreando niños completos, conservando la dependencia temporal dentro de cada niño. La amplitud de sensibilidad confirma que nueve niños de prueba por semilla todavía constituyen una muestra pequeña.

## Resultados por trayectoria

Promedio simple del AUC de las tres semillas:

| Trayectoria | AUC medio aproximado |
|---|---:|
| Carga progresiva | 0,5653 |
| Recuperación | 0,5252 |
| Estable | 0,5418 |
| Detonante repentino | 0,5398 |

Ninguna trayectoria alcanzó un rendimiento fuerte y estable. La carga progresiva mejoró respecto de la prueba corta, pero en una semilla tuvo sensibilidad `0,0313`. Los detonantes repentinos continúan siendo especialmente difíciles porque el pico temporal es breve y la etiqueta diaria es poco frecuente.

## Resultados por cobertura

No apareció una relación monotónica entre cobertura y AUC. Esto se explica parcialmente porque los segmentos también difieren en trayectoria y prevalencia; no son grupos aleatorizados comparables.

- `COMPLETE`: AUC medio aproximado `0,5502`.
- `MEDIUM`: AUC medio aproximado `0,5731`.
- `SPARSE`: AUC medio aproximado `0,4811` en las dos semillas donde apareció.
- `VERY_SPARSE`: AUC medio aproximado `0,5264` en las dos semillas donde apareció.

La cobertura sigue afectando la confianza y la disponibilidad de señales, pero estas iteraciones no permiten atribuir causalmente las diferencias de AUC a la cobertura.

## Comportamiento longitudinal de confianza

Se evaluaron cuatro snapshots por niño de prueba: días 30, 90, 180 y 365.

| Semilla | Profundidad inicial | Profundidad final | Confianza media | Ancho medio intervalo | Dirección correcta |
|---:|---:|---:|---:|---:|---:|
| 271 | 0,2464 | 0,8022 | 0,8013 | 0,1968 | 8/9 |
| 389 | 0,2362 | 0,8306 | 0,8300 | 0,1813 | 6/9 |
| 577 | 0,2620 | 0,8820 | 0,8416 | 0,1764 | 7/9 |

La profundidad aumentó en todas las cohortes y la dirección anual coincidió en 20 de 27 niños (`74,1 %`). Esto valida el comportamiento técnico longitudinal, pero `confidence` sigue representando calidad y estabilidad de evidencia, no probabilidad de acierto.

## Conclusión

### Resultado funcional

**APROBADO.** Las tres iteraciones conservaron separación por niño, point-in-time, calibración reservada, bootstrap, intervalos, segmentación y limpieza de datos.

### Resultado de calibración

**APROBADO COMO VALIDACIÓN SINTÉTICA.** Brier y ECE mejoraron en las tres semillas, con pendientes de calibración positivas.

### Resultado predictivo

**INSUFICIENTE PARA PREVENCIÓN CLÍNICA.** El AUC medio es moderado, la sensibilidad es baja y el umbral por costo no generalizó consistentemente.

## Recomendaciones surgidas de esta ronda

1. Acordar una sensibilidad mínima clínica antes de elegir el umbral.
2. Evaluar relaciones de costo `FN:FP` superiores a `5:1` y mostrar la curva completa de sensibilidad/especificidad.
3. Seleccionar el umbral con bootstrap por niño y exigir mejora robusta fuera de una sola partición.
4. Mantener calibración y evaluación en niños separados.
5. Aumentar niños reales positivos antes de reutilizar estos umbrales.
6. Mejorar señales recientes y de tendencia para carga progresiva y detonantes repentinos.
7. No interpretar buena calibración como buena detección: el modelo puede estar bien calibrado y aun así omitir eventos.

## Reproducción

```bash
python -m scripts.multiseed_statistical_iterations --seeds 271,389,577 --cases 48 --days 365
python -m pytest tests/test_multiseed_statistical_iterations.py -q
```

La ejecución no usa OpenAI, genera los datos de cada semilla por separado y los elimina automáticamente mediante un bloque `finally`.
