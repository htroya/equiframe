# Evaluación híbrida de un ETL declarado

`equiframe verify assess` aplica las reglas declaradas del contrato, un
Isolation Forest preentrenado y una segunda comparación de contenido en R.
El contrato, las capturas y la referencia independiente se preparan como en
la [guía de aceptación](quickstart.md#5-run-the-installed-etl-acceptance-example).
Para un `run.json` completo
con la política de comparación predeterminada, se puede pasar directamente
el recibo y la referencia Arrow IPC.

Una migración de un plan tabular puede usar `verify assess` para evaluar el
recibo de cada motor. Si un índice de Pandas representa posiciones de trabajo
y la identidad consta en las columnas del contrato, declara `index="ignore"`
con su justificación en la solicitud. La referencia debe fijar la huella de
esa política. La comparación conserva la captura del índice como evidencia
y exige tipos físicos exactos para las columnas evaluadas. Para convertir un
archivo o cambiar un conjunto de datos de motor, usa la
[API de lectura y conversión](lectura-conversion.md). Los
[planes relacionales](migration-ir.md) ejecutan las operaciones de ETL en los
motores seleccionados.

```shell
equiframe verify assess request.json --reference-binding binding.json --require-execution --output evidence
equiframe verify assess-execution run.json expected.arrow --reference-binding binding.json --output evidence
```

El informe reúne la verificación del contrato y, para cada salida, el perfil,
el puntaje y el umbral del bosque, la comparación exacta y el resultado en R.
Se guarda en `evidence/<verification_id>-assessment/report.json`.
Una divergencia del contrato produce código `1`, aunque el bosque no alerte.
El código `0` requiere el contrato aprobado, un puntaje evaluable y la
confirmación en R. Una alerta de volumen puede coexistir con equivalencia
confirmada. Los códigos `2` y `3` impiden publicar y reflejan, respectivamente,
entrada inválida o evidencia incompleta. El [ejemplo de CI](../examples/integrations/accept_in_ci.py)
acepta los modos `assess` y `assess-execution` y exige código `0` y `publishable: true`.

## Modelo y comparación independiente

- El bosque genérico utiliza `log(1 + filas de salida)` y la razón entre las
  filas de salida y la suma de las filas de las capturas de entrada. Registra
  cuándo el denominador es cero o no existe. El ajuste usa 24.576 perfiles
  sintéticos y la calibración otros 8.192. El generador representa los volúmenes
  de copias, filtros, agregaciones y uniones, con semillas distintas y un nivel
  de calibración nominal de 0,10. El modelo de 128 árboles y su huella se incluyen como JSON y la
  inferencia funciona sin scikit-learn. El [generador](../tools/train_volume_detector.py)
  documenta las distribuciones y las semillas.
- Una salida vacía puede recibir un puntaje mediante el número de filas, aun
  cuando el cociente entre salida y entrada quede indefinido. Si el proceso
  exige filas de salida, declara esa condición en el contrato y verifica el
  caso vacío. Un centavo de diferencia con volumen constante conserva las
  variables de este modelo y se detecta en la comparación de contenido.
- Un cambio en los valores puede conservar el volumen. Una agregación,
  expansión o lote inusual también puede ser legítimo. Las alertas ayudan
  a investigar cambios de volumen y el acuerdo con la referencia respalda
  la decisión sobre contenido. La calibración sintética carece de una
  estimación de error para dominios reales. El [modelo de SERCOP](sercop-pretrained.md)
  conserva su propio perfil y alcance.
- `--rscript auto` utiliza la distribución incluida cuando está disponible y
  puede usar `Rscript` del sistema en otros entornos. Se puede indicar un
  ejecutable explícito con `--rscript`. La revisión aplica los límites y tipos
  admitidos por la [API de revisión en R](r_review.md). Si faltan observaciones
  completas o los comparadores discrepan, el informe no autoriza publicar.
