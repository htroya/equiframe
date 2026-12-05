# Revisión operativa en R de EquiFrame 0.16.5

La referencia es el código publicado de EquiFrame 0.16.4, etiqueta `v0.16.4`. La comparación se hizo en Windows 11 con CPython 3.13.15, Arrow 25.0.1 y el R 4.6.2 incluido en la biblioteca. Ambas versiones usaron las mismas entradas y el mismo entorno en ejecuciones consecutivas. Cada carga tuvo una ejecución de calentamiento y cinco mediciones.

Se utilizaron tres tablas sintéticas. La primera tiene 6.500 filas y seis columnas de enteros. La segunda reúne 4.800 filas con texto, moneda, importes decimales, valores ausentes y una variable lógica. La tercera contiene 5.600 filas con fechas, marcas de tiempo y valores de coma flotante. El reloj del cotejo completo abarca la lectura y verificación de las capturas, la preparación del transporte, la ejecución de R y la comprobación del dictamen. La generación de las entradas queda fuera de ese tiempo.

La métrica de rendimiento es la suma de las medianas de las tres cargas. Pasó de 20,5564 a 16,4753 segundos, una reducción del 19,85 %. Las reducciones individuales fueron 21,59 %, 17,20 % y 19,08 %, respectivamente. Las tres cargas conservaron la misma huella del transporte y terminaron con el mismo dictamen equivalente. El registro también informa la mediana de preparar el transporte por separado.

El ensayo de calendario cruzó fechas Arrow de 32 y 64 bits. Cada combinación incluyó una salida equivalente y otra que cambió un día, para un total de ocho casos. La versión 0.16.4 resolvió dos y declaró seis sin evaluación. La versión 0.16.5 completó los ocho con el dictamen esperado. Las pruebas de regresión comprueban que las fracciones de día se rechazan y que una especificación incompatible se identifica antes de leer las tablas.

Las observaciones corresponden a las cargas y al entorno indicados. Constituyen una comprobación funcional posterior al estudio SERCOP y quedan separadas de sus medidas de sensibilidad y falsas alarmas.

Para reproducir el ensayo, instala las dependencias en un entorno con Arrow, usa el mismo intérprete en ambas ejecuciones y apunta `--import-root` al directorio `src` de cada etiqueta. El script registra las huellas de la implementación Python y del programa R medidos. Cuando se prueba un árbol de código con una distribución instalada de otra versión, `installed_version` conserva la versión de sus metadatos y `label` identifica el código medido.

```text
python -I -B validation/maturity-20261205/measure_r_review.py --import-root /path/to/v0.16.4/src --label 0.16.4 --output before.json
python -I -B validation/maturity-20261205/measure_r_review.py --import-root /path/to/v0.16.5/src --label 0.16.5 --output after.json
```
