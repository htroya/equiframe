# Cuadernos públicos de EquiFrame

Los dos primeros cuadernos son ejercicios de iniciación. El tercero muestra
cómo usar la evaluación híbrida de EquiFrame para revisar un ETL con datos de
Kaggle. Los tres se pueden abrir en Google Colab o en Jupyter.

| Cuaderno | Actividad | Google Colab |
| --- | --- | --- |
| [Revisar dos listados de ventas](01_instalacion_y_uso.ipynb) | Comparar cinco líneas por clave. Leer el resultado al cambiar el orden, una cantidad o la presencia de una fila. | [Abrir](https://colab.research.google.com/github/htroya/equiframe/blob/main/docs/notebooks/01_instalacion_y_uso.ipynb) |
| [Comprobar totales por pedido](02_kaggle_10000_tres_motores.ipynb) | Sumar siete líneas con Pandas, Polars y DuckDB. Detectar un cambio por pedido aunque se conserve el total global. | [Abrir](https://colab.research.google.com/github/htroya/equiframe/blob/main/docs/notebooks/02_kaggle_10000_tres_motores.ipynb) |
| [Auditar un ETL de ventas con EquiFrame, Isolation Forest y R](03_isolation_forest.ipynb) | Ejecutar un ETL nativo, comparar con una referencia independiente, inferir con el bosque preentrenado incluido y comprobar la salida con R. | [Abrir](https://colab.research.google.com/github/htroya/equiframe/blob/main/docs/notebooks/03_isolation_forest.ipynb) |

## Ejecución y datos

Ejecuta las celdas en orden con CPU. La primera instala EquiFrame 0.16.1 y
muestra la versión. Los ejemplos usan [Online Retail](https://doi.org/10.24432/C5BW33),
de Daqing Chen (UCI), con [licencia CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
El cuaderno avanzado descarga la [copia de Kaggle, versión 1](https://www.kaggle.com/datasets/carrie1/ecommerce-data),
verifica la huella del CSV y extrae 83.751 líneas. Las ejecuciones controladas
usan las 873 líneas de un día o un subconjunto indicado en el cuaderno.

## Verificación

Los dos cuadernos iniciales se ejecutaron en Jupyter sobre Windows x64.
El tercero se ejecutó completo en Jupyter sobre Linux x64 con Python 3.13.18,
EquiFrame 0.16.1 y el runtime de R incluido. Cada cuaderno conserva sus salidas.
La [guía de evaluación híbrida](https://github.com/htroya/equiframe/blob/v0.16.1/docs/hybrid-assessment.md)
describe el alcance del modelo preentrenado y los códigos de decisión.

En la prueba de formato largo, el modelo dio una alerta de volumen y ambas
comparaciones confirmaron la equivalencia. En los controles de facturas
fusionadas y de un penique cambiado, el bosque quedó sin alerta y el cotejo
detectó las diferencias. El control con R indisponible bloqueó la carga por
evidencia incompleta.

Las prácticas anteriores de 10.000 transacciones y el ensayo sintético de
Isolation Forest se conservan en [la etiqueta v0.16.1](https://github.com/htroya/equiframe/tree/v0.16.1/docs/notebooks).
