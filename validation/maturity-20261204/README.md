# Aceptación de EquiFrame con tres fuentes reales

El banco ejecuta el mismo ETL declarativo en ambos sentidos de las tres parejas de motores. Una referencia calculada en Python a partir de los hechos de origen verifica cada salida. La CLI vincula las huellas de la entrada, el plan, el contrato y la referencia antes del cotejo exacto y de la revisión independiente con R. El ensayo usa bases DuckDB aisladas.

| Caso | Fuente y transformación | Fallo nativo inducido |
| --- | --- | --- |
| Contratación | SERCOP 2025, entrega `20261012-v1`. Adjudicaciones agrupadas por ID del comprador y moneda, con montos decimales y valores ausentes conservados. | Se pierde un comprador después de la agrupación. |
| Ventas | [UCI Online Retail](https://archive.ics.uci.edu/dataset/352/online%2Bretail). Importes en GBP calculados con cantidad firmada por precio unitario decimal, con cuatro posiciones fraccionarias. | Se omiten notas de crédito. Un ensayo adicional mueve GBP 0,01 entre dos líneas del mismo país y conserva el total y las filas. |
| Inventario físico | [NYC Parks, Street Tree Census](https://data.cityofnewyork.us/Environment/2015-Street-Tree-Census-Tree-Data/uvpi-gqnh). Unión izquierda con un catálogo de especies fijado a partir del período de ajuste. | La unión interna pierde árboles sin especie conocida. |

El período de cada partición y la política de inclusión están en `prepare_inputs.py`. Cada una de las tres fuentes aporta 8.192 filas para ajuste, calibración y evaluación, con unidades de negocio disjuntas. Los archivos y las etapas se comprueban mediante SHA-256. SERCOP se toma de los Parquet oficiales de la entrega ya disponible en la VM. Los conjuntos de inventario y ventas son históricos y sirven para probar el comportamiento de la biblioteca.

## Reproducir

Ejecuta los comandos con el mismo entorno Python que contiene el candidato de EquiFrame, Pandas, Polars, DuckDB, PyArrow y scikit-learn. La preparación de la hoja de cálculo requiere `openpyxl==3.1.5`. EquiFrame 0.16.2 identifica la biblioteca base. El código local de desarrollo incorpora la señal condicionada a la referencia.

```sh
python fetch_inputs.py descargas
python prepare_inputs.py --downloads descargas --retail-xlsx descargas/retail.xlsx \
  --sercop-parquet /ruta/a/dataset/anual/parquet --output insumos
python run_acceptance.py --fixtures insumos --output matriz --rscript /ruta/a/Rscript
python run_acceptance.py --fixtures insumos --output preliminar --smoke --rscript /ruta/a/Rscript
python audit_evidence.py --smoke-dir preliminar --output integridad --rscript /ruta/a/Rscript
python run_cent_transfer.py --fixtures insumos --output centavo --rscript /ruta/a/Rscript
python evaluate_detector.py --fixtures insumos --output modelo
```

La CLI usa R embebido si se omite `--rscript` en un entorno compatible. En Linux ARM64 se usó R 4.6.2 nativo. `--smoke` ejecuta una sola dirección con 768 filas por dominio. `--rows 768` usa esas mismas filas y conserva las seis direcciones. Los directorios de salida deben ser nuevos. Cada ejecución genera sus propios recibos. Las copias de trabajo, las bases y los modelos de entrenamiento quedan fuera de la publicación.

## Criterios de aceptación

1. Cada plataforma evaluada debe aprobar las 18 ejecuciones conformes y bloquear las 18 divergentes. Un error de ejecución o una comparación incompleta quedan registrados con su causa y no autorizan carga.
2. El destino solo se actualiza al vincular un resultado aprobable al mismo artefacto de salida. Se prueba que R ausente, evidencia incompleta y divergencias impiden la carga. Se interrumpe un proceso con una transacción abierta y se coteja que el destino conserva exactamente sus filas. Dos cargas del mismo artefacto deben producir el mismo contenido.
3. Para Isolation Forest se mide la sensibilidad, falsas alarmas y cobertura por dominio, tanto del puntaje absoluto como de la diferencia de puntajes frente al resultado esperado. Se fijan como objetivos de evaluación al menos 95 % de sensibilidad, como máximo 5 % de falsas alarmas y cobertura completa por dominio, con intervalos de Wilson. Los lotes de calibración se reservan antes de la evaluación. Las cinco alteraciones por lote son controladas. Las salidas normales reordenan las filas con el mismo significado. La señal condicionada presupone una referencia vinculada y no estima el desempeño sin ella. El cotejo exacto y R tienen evidencia y dictamen propios.

La liberación requiere además construir un wheel nuevo, instalarlo desde TestPyPI en entornos limpios, comprobar los componentes que incluye en las plataformas anunciadas y cotejar sus huellas antes de promover esos mismos archivos.

## Isolation Forest en los lotes reservados

Se ajustaron y calibraron candidatos de 128 árboles por dominio con 64 lotes normales de cada partición. Se observaron el volumen, la proporción de valores ausentes y distintos, y la proporción de vínculos ausentes. Se evaluaron 64 salidas correctas y 320 alteradas por dominio. Los casos correctos reordenan las filas. Los fallos incluyen vaciado, pérdida de una fila, duplicado, cambio compensado de valores y borrado de un valor conocido.

| Dominio | Bosque publicado con referencia, detecciones/320 | Candidato con referencia, detecciones/320 | Candidato con referencia, cambios compensados/64 | Falsas alarmas absolutas del candidato/64 |
| --- | ---: | ---: | ---: | ---: |
| Contratación | 181 | 221 | 2 | 1 |
| Ventas | 192 | 288 | 47 | 6 |
| Inventario | 192 | 221 | 9 | 4 |

Los candidatos con referencia evaluaron todos los casos. No alertaron en las salidas correctas reordenadas, que conservaban el perfil de referencia. Los tres quedaron por debajo de la meta de sensibilidad. El estudio no sustituye el cotejo exacto ni la revisión con R. Los resultados por escenario y sus intervalos están en `resultados-isolation-forest.json` y en el recibo ARM64 del mismo banco.

## Identidad del código y controles de evidencia

La rama local parte del commit `5ce2d2f2cd81cfe71a1a94e4c3766a2a85941418`. Las huellas de los cuatro módulos modificados coincidieron en Windows y Linux ARM64 al cerrar los controles. La matriz evalúa también casos donde no aparece la señal de Isolation Forest, para comprobar que la decisión exacta siga bloqueando la carga.

| Módulo | SHA-256 de la copia validada |
| --- | --- |
| `_batch_assessment.py` | `ef2d8f80600c1f8cb0cb9db79034c2a9deec75b451b33381209aab83fa10c2f1` |
| `_sercop.py` | `2632a532495ee1bcb06cdc52a95eb53fe770f9b620293867cf5a5a7cc645932c` |
| `profiles.py` | `f15a670f3a046b60b4f43551229979ba4130b4f9e0e0fd86568cacbd9f0fb59a` |
| `verify.py` | `358564a9d00e51e8eae474e7ddd391fb0c867ac6ce4c96925e55e3d597cd9469` |

La comparación de identidad del archivo de referencia antes de capturarlo devolvía fallo de integridad si el archivo no existía. Se corrigió la conversión de esa ausencia a evidencia incompleta. El banco de integridad confirmó el código 3 cuando falta la referencia, el código 1 cuando se trunca la salida y el código 3 cuando no coincide la vinculación. Pasaron 37 pruebas de regresión dirigidas, Ruff y mypy estricto.

La segunda preparación reprodujo las huellas de las nueve particiones y la del manifiesto `a61c87dd95f7fac8aa9694258692812894c8f8f5f9cced67e3f2920418d7bad5`. Los recibos usan el mismo manifiesto. Los archivos fuente y las bases de pruebas quedaron fuera del código.

## Resultado de la evaluación

| Plataforma | Filas de entrada por dominio | Salidas correctas aprobadas | Salidas alteradas bloqueadas | Recuperaciones y recargas exactas |
| --- | ---: | ---: | ---: | ---: |
| VM de tesis, Ubuntu ARM64 con R 4.6.2 nativo | 8.192 | 18/18 | 18/18 | 3/3 |
| Windows x64 con R 4.6.2 embebido | 768 | 18/18 | 18/18 | 3/3 |

Las 72 ejecuciones cubrieron las seis direcciones entre Pandas, Polars y DuckDB en cada dominio y plataforma. Se bloquearon además dos redistribuciones de GBP 0,01 con las mismas filas y el mismo total, 18 casos de integridad y seis solicitudes sin confirmación de R. La prueba de interrupción terminó el proceso durante una transacción abierta y verificó el estado exacto tras reabrir el destino.

Las corridas de Windows con 8.192 filas de contratación registraron entre 104,8 y 133,4 segundos en los casos completados antes de priorizar la matriz de 768 filas. En la matriz terminada, el tiempo mediano por caso fue de 44,65 segundos en Windows y 91,88 segundos en ARM64. Los tamaños de entrada y los entornos fueron distintos. Ambos tiempos incluyen la migración, el cotejo, la generación de recibos y R.

El [criterio de promoción](criterio-promocion.json) confirma que se cumplieron las condiciones técnicas del banco. Los candidatos de Isolation Forest no alcanzaron el objetivo por dominio. La promoción de un wheel nuevo exige todavía construirlo y verificar la distribución exacta en los entornos de publicación. La versión base verificada para esta evaluación sigue siendo 0.16.2.
