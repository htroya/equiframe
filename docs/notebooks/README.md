# Cuadernos públicos de EquiFrame

Los dos primeros cuadernos son ejercicios breves de iniciación. El tercero
combina un flujo ETL, comparación exacta e Isolation Forest con datos de Kaggle.
Los tres se pueden abrir en Google Colab o en un kernel de Jupyter.

| Cuaderno | Actividad | Google Colab |
| --- | --- | --- |
| [Revisar dos listados de ventas](01_instalacion_y_uso.ipynb) | Comparar cinco líneas por clave. Leer el resultado al cambiar el orden, una cantidad o la presencia de una fila. | [Abrir](https://colab.research.google.com/github/htroya/equiframe/blob/main/docs/notebooks/01_instalacion_y_uso.ipynb) |
| [Comprobar totales por pedido](02_kaggle_10000_tres_motores.ipynb) | Sumar siete líneas con Pandas, Polars y DuckDB. Detectar un cambio por pedido aunque se conserve el total global. | [Abrir](https://colab.research.google.com/github/htroya/equiframe/blob/main/docs/notebooks/02_kaggle_10000_tres_motores.ipynb) |
| [Auditar un ETL de ventas con EquiFrame e Isolation Forest](03_isolation_forest.ipynb) | Agregar 83.751 líneas por día y factura, cotejar contra una referencia independiente, controlar la carga a Parquet y puntuar perfiles diarios con Isolation Forest. | [Abrir](https://colab.research.google.com/github/htroya/equiframe/blob/main/docs/notebooks/03_isolation_forest.ipynb) |

## Ejecución

Abre el cuaderno en Colab y ejecuta las celdas en orden con CPU. La primera
celda de código instala EquiFrame 0.16.1 y muestra la versión utilizada. Los
dos primeros cuadernos incluyen sus filas de partida. El tercero descarga
la versión indicada de Kaggle y verifica la huella del CSV.

## Datos y atribución

Los ejercicios utilizan [Online Retail](https://doi.org/10.24432/C5BW33),
de Daqing Chen (UCI), con licencia [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
La extracción parte de la [copia de Kaggle, versión 1](https://www.kaggle.com/datasets/carrie1/ecommerce-data).
El caso avanzado conserva las cantidades negativas y trabaja en peniques
enteros tras verificar que la conversión es exacta.

## Verificación

Los tres cuadernos se ejecutaron completos con EquiFrame 0.16.1 en kernels
de Jupyter sobre Windows x64 con Python 3.13.18. Cada uno conserva sus salidas.

En el tercer cuaderno, el cotejo detectó 61 diferencias en el escenario
alterado y bloqueó su carga. Isolation Forest alertó sobre el fallo introducido
y sobre tres de los 18 días de prueba con salidas verificadas. Son resultados
de esta práctica con una sola fuente y un solo fallo introducido.

La práctica anterior con 10.000 transacciones y el ensayo sintético de Isolation
Forest permanecen en [el historial de la etiqueta v0.16.1](https://github.com/htroya/equiframe/tree/v0.16.1/docs/notebooks).
