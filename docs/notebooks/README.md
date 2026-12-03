# Cuadernos públicos de EquiFrame

Los dos primeros cuadernos son ejercicios breves de iniciación. Se pueden
ejecutar en orden en Google Colab o en un kernel de Jupyter con acceso a PyPI.

| Cuaderno | Actividad | Google Colab |
| --- | --- | --- |
| [Revisar dos listados de ventas](01_instalacion_y_uso.ipynb) | Comparar cinco líneas por clave. Leer el resultado al cambiar el orden, una cantidad o la presencia de una fila. | [Abrir](https://colab.research.google.com/github/htroya/equiframe/blob/main/docs/notebooks/01_instalacion_y_uso.ipynb) |
| [Comprobar totales por pedido](02_kaggle_10000_tres_motores.ipynb) | Sumar siete líneas con Pandas, Polars y DuckDB. Detectar un cambio por pedido aunque se conserve el total global. | [Abrir](https://colab.research.google.com/github/htroya/equiframe/blob/main/docs/notebooks/02_kaggle_10000_tres_motores.ipynb) |
| [Isolation Forest](03_isolation_forest.ipynb) | Entrenamiento, calibración, puntuaciones, umbral, falsas alarmas y omisiones. | [Abrir](https://colab.research.google.com/github/htroya/equiframe/blob/main/docs/notebooks/03_isolation_forest.ipynb) |

## Ejecución

En Colab, selecciona **Entorno de ejecución → Ejecutar todas** con CPU.
Las primeras celdas de los ejercicios instalan EquiFrame 0.16.1, muestran la
versión del paquete y después recorren los ejemplos con datos ya incluidos.
Al final de cada ejercicio puedes variar un parámetro y volver a ejecutar la celda.
El tercer cuaderno conserva su propia versión de EquiFrame y su
[recibo de ejecución](execution-isolation-forest.json).

## Datos y atribución

Los ejercicios incluyen extractos de [Online Retail](https://doi.org/10.24432/C5BW33),
de Daqing Chen (UCI), con licencia [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Se usaron filas de la [copia de Kaggle, versión 1](https://www.kaggle.com/datasets/carrie1/ecommerce-data).
En el segundo ejercicio, los precios de esas filas se expresan en peniques.

La práctica anterior con 10.000 transacciones y su [recibo de noviembre de 2026](https://github.com/htroya/equiframe/blob/v0.16.1/docs/notebooks/execution-20261119.json)
se conservan en la etiqueta [v0.16.1](https://github.com/htroya/equiframe/tree/v0.16.1/docs/notebooks).

## Verificación

Los dos ejercicios se ejecutaron completos con EquiFrame 0.16.1 en kernels de
Jupyter sobre Windows x64 con Python 3.13.18. Cada cuaderno conserva sus salidas,
incluidos los casos de equivalencia y las diferencias introducidas en la práctica.
