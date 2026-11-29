# Ensayo reservado de ausencias y tipos y de uniones

El ensayo del 28 de noviembre de 2026 aplicó los perfiles base del piloto
a dos transformaciones sobre procedimientos reales del SERCOP. El conjunto
anual y su manifiesto se identifican por SHA-256. Se reconstruyeron 23.726
fragmentos de ajuste, 4.703 de calibración y 4.949 en reserva. La ejecución
complementaria usó el wheel publicado de EquiFrame 0.15.8.

El protocolo se guardó antes de ejecutar las transformaciones. Se eligió
un fragmento de cinco procedimientos por grupo, con 32 grupos de ajuste,
24 de calibración y 24 reservados por familia. La selección de la reserva
exigió un importe presente y una relación con proveedor para activar los
fallos previstos. El ajuste y la calibración usaron salidas normales
confirmadas por una referencia independiente en Python. La comparación
evaluó las filas completas con su multiplicidad y conservó los importes
decimales y la clave compuesta de procedencia.

## Resultados

| Familia | Casos conformes | Fallos controlados | Detectados por las reglas parciales | Falsas alertas de las reglas |
| --- | ---: | ---: | ---: | ---: |
| Ausencias y tipos | 24 | 72 | 48 (66,67 %) | 0 de 24 |
| Uniones | 24 | 72 | 24 (33,33 %) | 0 de 24 |

En ausencias y tipos, las reglas parciales detectaron las 24 omisiones y
los 24 importes convertidos en ausentes. Los 24 cambios de un centavo
conservaron los conteos evaluados. En uniones, detectaron los 24 enlaces
duplicados por el aumento de filas. Las 24 omisiones de proveedor y las
24 asignaciones incorrectas conservaron la cardinalidad de la unión
izquierda. La referencia independiente clasificó por contenido los seis
tipos de fallo introducidos.

Cada familia produjo **un vector normal distinto** en el ajuste y **uno**
en la calibración, al comparar el estado y el valor de las observaciones
del perfil. Isolation Forest y MAD quedaron sin umbral estimable. Cada
detector registró 96 casos no evaluables por familia. El conjunto común para
estimar la ganancia del híbrido quedó vacío. La política híbrida conservó
las 48 y 24 alertas de las reglas, respectivamente, y dejó pendientes las
48 y 72 decisiones restantes.

Se realizaron **688 ejecuciones nativas** y **576 cotejos entre parejas**.
Pandas, Polars y DuckDB coincidieron en filas, perfiles y decisiones de
reglas para cada caso. Las parejas reutilizan los mismos casos y se
interpretan como comprobaciones de ejecución. Los resultados se limitan
al tamaño de fragmento, la selección, las operaciones y los perfiles
declarados. El ensayo no midió la hipótesis de costo ni comprendió una
revisión humana.

## Reproducción y custodia

Instala EquiFrame 0.15.8 con los extras de motores y aprendizaje en un
entorno externo al repositorio. Usa los cuatro archivos identificados en
el protocolo y el wheel publicado. El directorio de salida debe ser nuevo.

```bash
python -m pip install "equiframe[engines,ml]==0.15.8"
python validation/library_detection/sercop_reserved.py \
  --source /absolute/source \
  --wheel /absolute/equiframe-0.15.8-py3-none-any.whl \
  --output /absolute/new/evidence
```

El directorio de evidencia contiene el protocolo, los estados por caso y
los recuentos que se pueden cotejar con las parejas. El código verifica
primero el wheel instalado y los archivos de entrada. La salida no contiene
filas de fuente ni modelos ajustados. Las entradas originales permanecen
en la custodia del corpus.

- [Protocolo congelado](../validation/library_detection/results/sercop-reserved-20261128/protocol.json)
- [Recuentos verificados](../validation/library_detection/results/sercop-reserved-20261128/counts.json)
- [Código de reproducción](../validation/library_detection/sercop_reserved.py)
- [Evaluación complementaria de agregaciones](public-spending-evaluation.md)
