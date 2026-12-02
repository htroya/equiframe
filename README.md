# EquiFrame

[English](#english) | [Español](#espanol)

<a id="english"></a>

> **EquiFrame 0.16.0 Beta**
> SERCOP excludes missing amounts from grouped sums. The
> [CI example](docs/quickstart.md#5-run-the-installed-etl-acceptance-example) checks the final decision.
> Install [EquiFrame](https://pypi.org/project/equiframe/0.16.0/) and the optional,
> exactly paired [equiframe-benchmark](https://pypi.org/project/equiframe-benchmark/0.16.0/).
> [Release notes and SHA-256 hashes](https://github.com/htroya/equiframe/releases/tag/v0.16.0)
> identify the files for this version. See the [release procedure](docs/releasing.md).
>
> TestPyPI records. [EquiFrame](https://test.pypi.org/project/equiframe/0.16.0/) · [Benchmark](https://test.pypi.org/project/equiframe-benchmark/0.16.0/)

# EquiFrame: semantic comparison and dataframe migration

[0.16.0 documentation](https://github.com/htroya/equiframe/blob/v0.16.0/docs/index.md) |
[0.16.0 API](https://github.com/htroya/equiframe/blob/v0.16.0/docs/api.md) |
[Documentation by version](docs/versions.md) |
[Issues](https://github.com/htroya/equiframe/issues)

`equiframe sercop model` checks the pretrained model in the base installation.
On Windows and Linux x64, `equiframe sercop accept` runs the included R reviewer
offline when the model and exact comparison disagree. [SERCOP guide](docs/sercop-pretrained.md)

Use `equiframe sercop accept-execution` to check a completed `run.json` with
an independent Arrow reference and its binding.

[Hybrid ETL assessment](docs/hybrid-assessment.md) describes the contract, pretrained volume forest and independent R comparison added in 0.16.0.

**EquiFrame** checks whether tabular data and supported transformations preserve
their meaning when moving between **Pandas, Polars and DuckDB**. It reads files,
creates native dataframe objects, converts between engines and reports semantic
differences under explicit comparison policies.

Use it to check a dataframe refactor, validate an ETL result or add migration
checks to an existing application. Contracts describe keys, types, numeric
precision, missing values, duplicates, order and dates. The library works with
your own data, independently of procurement schemas, warehouses and cloud services.

The distribution is classified **Beta**. Existing stable APIs and persisted
formats retain their compatibility commitments; experimental workflows remain
explicitly identified. See the [readiness review](https://github.com/htroya/equiframe/blob/v0.16.0/docs/review-0132.md).


[Public-data detection study](docs/public-spending-evaluation.md) · [Exact verdicts and statistical alerts](docs/reliability.md).
Profile 1.2 is experimental.

## Install

EquiFrame supports **Python 3.10, 3.11, 3.12 and 3.13**.

```bash
python -m pip install "equiframe[files,engines,ml]==0.16.0"
python -m pip check
```

The base installation is `python -m pip install equiframe==0.16.0`. It includes Arrow and the pretrained SERCOP
Isolation Forest. Discrepancies can be reviewed offline with the bundled R
runtime on Windows and Linux x64. [SERCOP guide](https://github.com/htroya/equiframe/blob/v0.16.0/docs/sercop-pretrained.md).
Optional engines and machine-learning libraries are loaded when requested.

| Extra | Purpose |
| --- | --- |
| `files` | JSON, JSONL, CSV, delimited TXT, XML, Excel, Parquet and GeoJSON readers |
| `pandas`, `polars`, `duckdb` | The selected engine and Arrow transport |
| `engines` | Pandas, Polars, DuckDB and Arrow |
| `ml` | Isolation Forest with scikit-learn and NumPy |
| `eda`, `eda-charts` | Experimental exploratory analysis and optional charts |

The standalone `review_with_r` API accepts an existing `Rscript` executable.
See [dependencies](https://github.com/htroya/equiframe/blob/v0.16.0/docs/dependencies.md)
and [supported ranges](https://github.com/htroya/equiframe/blob/v0.16.0/pyproject.toml).

Use `equiframe sercop accept-execution` to check a completed `run.json` with
an independent Arrow reference and its binding. The report identifies failed
input or output constraints and retains the comparison, Isolation Forest and R findings.

### Architect demo

Install the DuckDB extra before running the demo. Choose a new output directory for each run.

```bash
python -m pip install "equiframe[duckdb]==0.16.0"
python -I -m equiframe doctor --extra duckdb
python -I -m equiframe demo --role architect --output sql-good
```

## Quick start

Beta 0.16.0 includes `verify accept`. The [ETL quickstart](docs/quickstart.md#5-run-the-installed-etl-acceptance-example)
generates a sample CSV, its reference binding and the requests for three CI
outcomes. The checks return 0 for acceptance, 1 for a difference and 3 for
unavailable evidence.

Local file reading and comparison need no EquiFrame account or API key.
Install the extra for the engine you use. The SERCOP command can run the included
R reviewer offline on Windows and Linux x64 with glibc.

### Read a file and choose its destination

With the `files` and `engines` extras installed, provide an existing file:

```python
import equiframe as ef

with ef.load_dataset("orders.json") as loaded:
    print(loaded.info.to_dict())
    pandas_df = loaded.pandas

    with ef.convert_dataset(loaded, target="polars") as converted:
        polars_df = converted.frame

    with ef.convert_dataset(loaded, target="duckdb") as converted:
        relation = converted.frame
        print(relation.limit(5).df())
```

EquiFrame reports columns, detected types and row count. The initial load
constructs Pandas; `target` selects the native object exposed as `loaded.frame`.
Later conversions consume the selected native frame and record its provenance.
Keep the context open while using an owned DuckDB relation.

Select a destination directly:

```python
import equiframe as ef

with ef.load_dataset("orders.parquet", target="polars") as loaded:
    polars_df = loaded.frame
```

Pass `DatasetReadOptions` for multiple Excel sheets, nested JSON/XML, ambiguous
delimiters or exact column representations. The
[file-reading guide](https://github.com/htroya/equiframe/blob/v0.16.0/docs/lectura-conversion.md)
describes supported forms, preserved representations and resource limits.

```bash
equiframe dataset load orders.json
equiframe dataset load orders.json --target polars
equiframe dataset inspect orders.parquet
```

The first command asks for a destination in an interactive terminal. Supply
`--target` in automated jobs. Invalid inputs return a nonzero exit and an error
on `stderr`.

### Migrate your own data across engines

EquiFrame supports all six directions among Pandas, Polars and DuckDB.
For example, select Polars when loading invoices and convert the resulting
native frame to a DuckDB relation.

```python
import equiframe as ef

with ef.load_dataset("invoices.parquet", target="polars") as source:
    with ef.convert_dataset(source, target="duckdb") as result:
        print(result.frame.limit(5).df())
```

For ETL, declare the source engine, target engine, contract and a supported
relational plan. Use `ef.migrate` or `equiframe migration run` to execute it,
compare the two outputs and check an independent reference. The packaged
SERCOP detector has its own profile. The conversion and native ETL APIs work
with other domains using their own contracts.
[Native ETL](https://github.com/htroya/equiframe/blob/v0.16.0/docs/migration-ir.md) ·
[Examples](https://github.com/htroya/equiframe/blob/v0.16.0/docs/journeys.md)

## Compare independently produced results

This example deliberately changes one amount:

```python
from pathlib import Path

import pandas as pd
import polars as pl

import equiframe as ef

original = pd.DataFrame({"id": [1, 2], "amount": [100, 200]})
migrated = pl.DataFrame({"id": [1, 2], "amount": [100, 201]})

result = ef.diff(original, migrated, keys=["id"], work_dir=Path("equiframe-runs"))
print(result.state)  # different
print(result.complete)
```

Inspect differences with `ef.iter_differences(result.differences)`. Enforce
acceptance with `ef.assert_equivalent(result)`; divergent or incomplete results
raise `ef.EquivalenceAssertionError`. Operational failures use the
`ef.EquiFrameError` hierarchy, including `DatasetReadError`,
`MissingDependencyError` and `InvalidExecutionInput`. See the
[API reference](https://github.com/htroya/equiframe/blob/v0.16.0/docs/api.md)
for argument-validation exceptions and command-specific exits.

All six directed combinations of Pandas, Polars and DuckDB are supported.
A verdict concerns the supplied inputs and contract. Preserve `complete` and
unavailable-component states when deciding whether to accept a migration.

## Compare amounts by arbitrary groups

New in 0.13.1, compare exact sums for any grouping columns and numeric measure:

```python
import pyarrow as pa
import equiframe as ef

expected = pa.table(
    {
        "branch": ["A", "A", "B", "C", "D"],
        "currency": ["USD"] * 5,
        "sales": [40, 60, 0, 50, 9],
    }
)
candidate = pa.table(
    {
        "branch": ["A", "A", "B", "C", "E"],
        "currency": ["USD"] * 5,
        "sales": [90, 60, 25, 50, 7],
    }
)
summary = ef.compare_grouped(
    candidate,
    expected,
    by=("branch", "currency"),
    column="sales",
)
print(summary.modified_group_proportion)
print(summary.maximum_relative_difference)
print(summary.changed_from_zero_groups)
print(summary.group_coverage, summary.comparison_coverage)
```

The same API works for inventory by warehouse, expenses by department or amounts
by entity and currency. It reports missing and invalid groups explicitly; an
empty denominator is `None`. Metrics use exact Fractions and do not change the
existing row-equivalence checks. See the [grouped-comparison guide](https://github.com/htroya/equiframe/blob/v0.16.0/docs/grouped-comparison.md)
for formulas, tolerances, zero references, input types and bounded examples.

## ETL, rules, anomalies and R review

- **Data conversion:** `load_dataset` and `convert_dataset` move loaded data
  between native objects.
- **Transformation migration:** `check_migration` and `migrate` validate and run
  supported declarative plans: projections, filters, joins, aggregations, windows
  and ordering. Each engine executes its own native plan.
- **Semantic checks:** policies cover values, types, decimals, missing values,
  keys, multiplicity, order and time semantics.
- **Anomaly detection:** rules, Isolation Forest and MAD keep separate results.
  Fitting, calibration and inference are explicit operations.
- **Independent R review:** `review_with_r`, `finalize_with_r` and
  `finalize_execution_with_r` use a real R process and an explicit contract,
  preserving earlier alerts, disagreements and unavailable components.

See [entry points](https://github.com/htroya/equiframe/blob/v0.16.0/docs/choosing-api.md),
[semantics](https://github.com/htroya/equiframe/blob/v0.16.0/docs/semantics.md),
[migration](https://github.com/htroya/equiframe/blob/v0.16.0/docs/migration-ir.md)
and [R review](https://github.com/htroya/equiframe/blob/v0.16.0/docs/r_review.md).
Registered callbacks and SQL are trusted application code; EquiFrame does not
sandbox untrusted programs.

See the [standalone detection benchmark](https://github.com/htroya/equiframe/blob/aca391da416a2027762d7f5d91d6408f432eb9a7/docs/detection-benchmark.md)
for measured detection, false alarms and component API costs on generated cases,
including missed errors and correct changes of workload.
The [executed Isolation Forest notebook](docs/notebooks/03_isolation_forest.ipynb)
shows training, calibration, false alarms and missed faults. The
[0.14.0 evaluation receipt](validation/library_detection/results/public-spending-0140/manifest.json)
and [0.15.0 temporal evaluation](validation/library_detection/results/temporal-0150/README.md)
identify their respective wheels. The [inference timings](docs/performance.md#repetition-with-the-0151-wheel)
describe the synthetic 200-tree experiment.

## Run a complete example

The source distribution includes `examples/load_convert_compare.py`. It creates
temporary synthetic orders, loads Pandas, converts to Polars and DuckDB, checks
equivalence and verifies a deliberate one-row regression. Its files are removed
when finished:

```bash
python examples/load_convert_compare.py --rows 30000
```

Installed wheels provide the same example as
`python -m equiframe.examples.load_convert_compare --rows 30000`. Further
[examples](https://github.com/htroya/equiframe/blob/v0.16.0/docs/journeys.md)
and [recipes](https://github.com/htroya/equiframe/blob/v0.16.0/docs/recipes.md)
cover ETL, reconciliation and terminal usage.

## Compatibility and development

The [compatibility register](https://github.com/htroya/equiframe/blob/v0.16.0/docs/compatibility.md)
distinguishes stable interfaces and experimental capabilities. Advanced
orchestration, standalone pipelines, EDA and reduction remain experimental.
The separate `equiframe-benchmark` distribution remains Beta.

Releases use `MAJOR.MINOR.PATCH`: patches preserve documented contracts, minor
releases add compatible functionality, and breaking changes require migration
notes. During `0.x`, consult the
[upgrade guide](https://github.com/htroya/equiframe/blob/v0.16.0/docs/upgrading.md)
and [changelog](https://github.com/htroya/equiframe/blob/v0.16.0/CHANGELOG.md).
Release versions derive from reviewed Git tags.

The source distribution includes `src/`, `py.typed`, examples, tests, schemas and
release tools. Development uses **Ruff** for linting and formatting, **mypy** in
strict mode, and source and installed-distribution tests. The
[contribution guide](https://github.com/htroya/equiframe/blob/main/CONTRIBUTING.md)
provides commands and dependency locks.

## Support and license

Use the [issue tracker](https://github.com/htroya/equiframe/issues) for
reproducible bugs. Include package, Python and engine versions, operating system,
expected results and a shareable example. Sensitive reports belong in the
[private security channel](https://github.com/htroya/equiframe/security/advisories/new).

Hernán Troya (`htroya`) maintains releases and security handling without a fixed
response-time SLA. The reusable library and its scientific benchmark have
separate acceptance criteria.

Original code is licensed under
[MIT](https://github.com/htroya/equiframe/blob/main/LICENSE).
Bundled CycloneDX schemas retain Apache-2.0. See
[third-party notices](https://github.com/htroya/equiframe/blob/v0.16.0/THIRD_PARTY_NOTICES.md)
and [license scope](https://github.com/htroya/equiframe/blob/v0.16.0/NOTICE.md).

---

<a id="espanol"></a>

> **EquiFrame 0.16.0 Beta**
> SERCOP excluye de las sumas agrupadas los importes nulos que permite el contrato. El
> [ejemplo para CI](docs/quickstart.md#5-run-the-installed-etl-acceptance-example) comprueba la decisión integral.
> Instala [EquiFrame](https://pypi.org/project/equiframe/0.16.0/) y, si lo necesitas,
> [equiframe-benchmark](https://pypi.org/project/equiframe-benchmark/0.16.0/) de la misma versión.
> Las [notas de publicación y huellas SHA-256](https://github.com/htroya/equiframe/releases/tag/v0.16.0)
> identifican los archivos. Consulta el [procedimiento de publicación](docs/releasing.md).
>
> Registros en TestPyPI. [EquiFrame](https://test.pypi.org/project/equiframe/0.16.0/) · [Benchmark](https://test.pypi.org/project/equiframe-benchmark/0.16.0/)

# EquiFrame: comparación semántica y migración de datos en Python

[Manual de 0.16.0](https://github.com/htroya/equiframe/blob/v0.16.0/docs/index.md) · [API de 0.16.0](https://github.com/htroya/equiframe/blob/v0.16.0/docs/api.md) · [Documentación por versión](docs/versions.md) · [Contribuir](CONTRIBUTING.md) · [Licencia MIT](LICENSE)


[Evaluación con datos públicos](docs/public-spending-evaluation.md) · [Fiabilidad y alertas estadísticas](docs/reliability.md).
Las características 1.2 son experimentales.

## ¿Qué es EquiFrame?

**EquiFrame** es una biblioteca Python para leer datos tabulares, trabajar con
Pandas, Polars y DuckDB y determinar qué cambia al migrar datos o transformaciones
entre esos motores. Compara valores y su significado bajo criterios explícitos:
tipos, precisión numérica, ausencias, claves, duplicados, orden y fechas.

Se integra en scripts, notebooks y procesos ETL. Ofrece una API Python y una CLI
para cargar archivos, convertir objetos nativos, comparar resultados y obtener
informes de las diferencias encontradas.

Compatible con **Python 3.10–3.13**. Consulta la
[guía de compatibilidad](docs/compatibility.md) para conocer las interfaces
estables y las capacidades experimentales.

## Contenido

- [Funciones principales](#funciones-principales)
- [Instalación](#instalación)
- [Dependencias](#dependencias)
- [Primeros pasos](#primeros-pasos)
- [ETL y detección de diferencias](#etl-y-detección-de-diferencias)
- [Documentación](#documentación)
- [Origen del proyecto](#origen-del-proyecto)
- [Ayuda y desarrollo](#ayuda-y-desarrollo)
- [Contribuciones](#contribuciones)
- [Licencia](#licencia)

## Funciones principales

- **Lectura multiformato:** CSV, TXT delimitado, JSON, JSONL, XML, Excel, Parquet
  y GeoJSON. Detecta estructura, columnas y tipos; permite precisar opciones
  cuando existen varias hojas, registros anidados o delimitadores ambiguos.
- **Objetos nativos:** carga los datos en Pandas y entrega un DataFrame de Pandas,
  un DataFrame de Polars o una relación DuckDB según el destino elegido.
- **Conversión entre motores:** admite las seis direcciones entre Pandas, Polars
  y DuckDB, con identidad de origen y controles de preservación de datos.
- **Comparación semántica:** identifica diferencias en valores, tipos, decimales,
  nulos/NaN, claves, multiplicidad, orden y fechas según el contrato seleccionado.
- **ETL y migración:** ejecuta planes declarativos con filtros, proyecciones,
  joins, agregaciones, ventanas y ordenación mediante compiladores nativos;
  compara los resultados entre motores.
- **Reglas y detección de anomalías:** combina reglas operativas con Isolation
  Forest y MAD, con entrenamiento, calibración e inferencia separados.
- **Revisión independiente con R:** añade una comprobación opcional de los
  resultados con un proceso R real y conserva las alertas de los otros componentes.
- **Resultados inspeccionables:** produce diferencias, informes y estados que
  distinguen equivalencia, divergencia y evaluación incompleta.
- **Benchmark separado:** `equiframe-benchmark` ofrece escenarios, evaluación
  pareada y reproducción de estudios sin añadir esa dependencia al núcleo.

## Instalación

Instala los extras necesarios para tu trabajo:

```bash
python -m pip install "equiframe[files,engines,ml]==0.16.0"
python -m pip check
```

La instalación base puede hacerse con `python -m pip install equiframe==0.16.0`. Incluye Arrow y el
Isolation Forest preentrenado.
En Windows y Linux x64, la revisión SERCOP de discrepancias usa el R
incluido y funciona sin conexión. [Guía SERCOP](https://github.com/htroya/equiframe/blob/v0.16.0/docs/sercop-pretrained.md).
Selecciona los extras necesarios para tu trabajo; el núcleo no importa los
motores opcionales al ejecutar `import equiframe`.

Para instalar un wheel local:

```bash
python -m pip install "./equiframe-0.16.0-py3-none-any.whl[files,engines,ml]"
```

El benchmark se instala por separado, después del núcleo:

```bash
python -m pip install equiframe-benchmark==0.16.0
```

Consulta la [guía de instalación](https://github.com/htroya/equiframe/blob/v0.16.0/docs/installed-private.md) para entornos aislados,
dependencias y comprobación de los artefactos recibidos.

## Dependencias

La base utiliza Pydantic, Typer, typing-extensions y tzdata.
Las dependencias de ejecución se seleccionan por capacidad:

| Extra | Para qué se utiliza |
|---|---|
| `files` | Lectura multiformato: Pandas, Arrow, openpyxl, xlrd y defusedxml. |
| `pandas`, `polars`, `duckdb` | Uso del motor correspondiente. |
| `engines` | Pandas, Polars, DuckDB y Arrow. |
| `ml` | Isolation Forest y cálculo numérico con scikit-learn y NumPy. |
| `eda`, `eda-charts` | Análisis exploratorio y gráficos opcionales. |

La API `review_with_r` también admite un `Rscript` existente.
Las [versiones admitidas](https://github.com/htroya/equiframe/blob/v0.16.0/pyproject.toml) y los
[detalles de compatibilidad](https://github.com/htroya/equiframe/blob/v0.16.0/docs/compatibility.md) describen el soporte declarado.

El comando `equiframe sercop accept-execution` valida un `run.json` con la
referencia independiente en Arrow y su vinculación. El informe identifica
las restricciones incumplidas y conserva los resultados de la comparación,
Isolation Forest y R.

### Demo de arquitecto

Instala el extra de DuckDB antes de ejecutar el demo y usa un directorio nuevo para cada corrida.

```bash
python -m pip install "equiframe[duckdb]==0.16.0"
python -I -m equiframe doctor --extra duckdb
python -I -m equiframe demo --role architect --output sql-good
```

## Primeros pasos

La beta 0.16.0 incluye `verify accept`. La [guía de primera verificación ETL](docs/quickstart.md#5-run-the-installed-etl-acceptance-example)
genera un CSV de ejemplo, su vínculo de referencia y tres escenarios de CI.
La CLI devuelve 0 al aceptar, 1 al detectar una diferencia y 3 cuando falta
evidencia.

### Leer un archivo y elegir el motor

```python
import equiframe as ef

with ef.load_dataset("ventas.json") as datos:
    print(datos.info.to_dict())
    pandas_df = datos.pandas

    with ef.convert_dataset(datos, target="polars") as convertido:
        polars_df = convertido.frame

    with ef.convert_dataset(datos, target="duckdb") as convertido:
        relacion = convertido.frame
        print(relacion.limit(5).df())
```

También puedes elegir el destino directamente:

```python
with ef.load_dataset("ventas.parquet", target="polars") as datos:
    polars_df = datos.frame
```

En la terminal, el comando sin destino pregunta qué motor deseas utilizar:

```bash
python -m equiframe dataset load ventas.json
python -m equiframe dataset load ventas.json --target polars
python -m equiframe dataset inspect ventas.parquet
```

La [guía de lectura y conversión](https://github.com/htroya/equiframe/blob/v0.16.0/docs/lectura-conversion.md) explica las opciones
para Excel, XML, JSON anidado, texto y GeoJSON, junto con los tipos conservados.

### Migrar tus propios datos entre motores

EquiFrame admite las seis direcciones entre Pandas, Polars y DuckDB. Por
ejemplo, carga tus ventas en Polars y convierte ese objeto nativo a DuckDB.

```python
import equiframe as ef

with ef.load_dataset("ventas.parquet", target="polars") as origen:
    with ef.convert_dataset(origen, target="duckdb") as resultado:
        print(resultado.frame.limit(5).df())
```

Para automatizar el ETL, declara los motores, el contrato y un plan relacional
con operaciones admitidas. `ef.migrate` y `equiframe migration run` ejecutan
el plan, comparan las salidas y las contrastan con una referencia independiente.
La conversión y el ETL nativo usan el contrato de tus datos. El detector
preentrenado tiene un perfil específico para SERCOP.
[ETL nativo](https://github.com/htroya/equiframe/blob/v0.16.0/docs/migration-ir.md) ·
[Ejemplos](https://github.com/htroya/equiframe/blob/v0.16.0/docs/journeys.md)

### Comparar resultados de dos motores

```python
from pathlib import Path

import pandas as pd
import polars as pl
import equiframe as ef

origen = pd.DataFrame({"id": [1, 2], "importe": [100, 200]})
migrado = pl.DataFrame({"id": [1, 2], "importe": [100, 201]})

resultado = ef.diff(origen, migrado, keys=["id"], work_dir=Path("equiframe-runs"))
print(resultado.state)  # different
print(resultado.complete)
```

Para aplicar una aceptación en un proceso automatizado, utiliza
`ef.assert_equivalent(resultado)`: una diferencia provoca una excepción.
Consulta [qué API elegir](https://github.com/htroya/equiframe/blob/v0.16.0/docs/choosing-api.md) para comparar objetos nativos,
capturas de archivos o resultados de una ejecución.

### Comparar montos por grupos

La versión 0.13.1 añade `compare_grouped` para cualquier clave de agrupación y
columna numérica. Por ejemplo:

```python
import pyarrow as pa
import equiframe as ef

referencia = pa.table(
    {
        "entidad": ["A", "A", "B", "C", "D"],
        "moneda": ["USD"] * 5,
        "monto": [40, 60, 0, 50, 9],
    }
)
candidato = pa.table(
    {
        "entidad": ["A", "A", "B", "C", "E"],
        "moneda": ["USD"] * 5,
        "monto": [90, 60, 25, 50, 7],
    }
)
resumen = ef.compare_grouped(
    candidato,
    referencia,
    by=("entidad", "moneda"),
    column="monto",
)
print(resumen.modified_group_proportion)
print(resumen.maximum_relative_difference)
print(resumen.changed_from_zero_groups)
print(resumen.group_coverage, resumen.comparison_coverage)
```

También funciona con ventas por sucursal, inventario por almacén y gastos por
departamento. Separa grupos ausentes, valores no evaluables y cambios desde cero;
las proporciones conservan su denominador. Consulta la [guía completa](docs/grouped-comparison.md).
La comparación semántica de filas y las funciones existentes conservan su significado.

El paquete se clasifica como **Beta** y conserva los compromisos de sus API y
formatos estables. Consulta la [revisión de preparación](docs/review-0132.md).

## ETL y detección de diferencias

Usa `convert_dataset` para convertir datos ya cargados. Para trasladar un plan
de transformación declarativo, usa `check_migration` y `migrate`; para coordinar
varias etapas, utiliza `run_workflow`. Cada motor ejecuta su propia implementación
nativa del plan admitido.

Las reglas y los detectores de anomalías tienen resultados separados.
Isolation Forest requiere ajuste y calibración adecuados a los datos.
La [evaluación autónoma de detección](https://github.com/htroya/equiframe/blob/aca391da416a2027762d7f5d91d6408f432eb9a7/docs/detection-benchmark.md)
presenta mediciones de detección, falsas alarmas y costo con casos generados,
junto con sus errores omitidos y límites de aplicación.
El [cuaderno ejecutado de Isolation Forest](docs/notebooks/03_isolation_forest.ipynb)
muestra entrenamiento, calibración, falsas alarmas y omisiones. El
[recibo de evaluación de 0.14.0](validation/library_detection/results/public-spending-0140/manifest.json)
y la [evaluación temporal de 0.15.0](validation/library_detection/results/temporal-0150/README.md)
identifican el wheel de cada estudio. Las [mediciones de inferencia](docs/performance.md#repetition-with-the-0151-wheel)
corresponden al escenario sintético de 200 árboles.
La [revisión con R](https://github.com/htroya/equiframe/blob/v0.16.0/docs/r_review.md) puede completar la decisión mediante
`finalize_with_r` o `finalize_execution_with_r`, manteniendo visibles las alertas
y los componentes que no pudieron evaluarse.

Los planes admitidos, políticas y límites se describen en
[semántica](https://github.com/htroya/equiframe/blob/v0.16.0/docs/semantics.md), [API](https://github.com/htroya/equiframe/blob/v0.16.0/docs/api.md) y [recetas](https://github.com/htroya/equiframe/blob/v0.16.0/docs/recipes.md).

## Documentación

- [Manual de la biblioteca](https://github.com/htroya/equiframe/blob/v0.16.0/docs/index.md) e [inicio en español](https://github.com/htroya/equiframe/blob/v0.16.0/docs/inicio.md).
- [Referencia de la API y CLI](https://github.com/htroya/equiframe/blob/v0.16.0/docs/api.md).
- [Ejemplos de uso completos](https://github.com/htroya/equiframe/blob/v0.16.0/docs/journeys.md).
- [Compatibilidad](https://github.com/htroya/equiframe/blob/v0.16.0/docs/compatibility.md) y [cambios entre versiones](https://github.com/htroya/equiframe/blob/v0.16.0/CHANGELOG.md).
- [Seguridad](https://github.com/htroya/equiframe/blob/main/SECURITY.md) y [licencias de terceros](https://github.com/htroya/equiframe/blob/v0.16.0/THIRD_PARTY_NOTICES.md).
- [Portal del proyecto y seguimiento técnico](https://github.com/htroya/equiframe/blob/v0.16.0/docs/index.md).

## Origen del proyecto

EquiFrame surge de un proyecto de investigación de Hernán Troya sobre
diferencias semánticas entre motores de procesamiento tabular. La biblioteca
puede usarse con datos propios y conserva el benchmark experimental como
distribución separada.

## Ayuda y desarrollo

Utiliza el [seguimiento de incidencias](https://github.com/htroya/equiframe/issues)
para consultas técnicas, errores reproducibles y propuestas. Indica la versión
de EquiFrame, Python, sistema operativo, motores y el resultado esperado.
Los casos mínimos compartidos deben usar datos que puedas publicar.

Para problemas sensibles, sigue la [política de seguridad](https://github.com/htroya/equiframe/blob/main/SECURITY.md).

## Contribuciones

Son bienvenidas las correcciones, mejoras de documentación y propuestas.
La [guía de contribución](https://github.com/htroya/equiframe/blob/main/CONTRIBUTING.md) describe cómo preparar el entorno,
ejecutar las comprobaciones y proponer cambios. Las instrucciones de desarrollo
y revisión se mantienen en el repositorio.

## Licencia

El código propio de EquiFrame y EquiFrame Benchmark se distribuye bajo
[MIT](https://github.com/htroya/equiframe/blob/main/LICENSE). Los componentes de terceros conservan sus licencias:
los esquemas CycloneDX incluidos mantienen Apache-2.0.
Consulta los [avisos de terceros](https://github.com/htroya/equiframe/blob/v0.16.0/THIRD_PARTY_NOTICES.md) y el [alcance de la licencia](https://github.com/htroya/equiframe/blob/v0.16.0/docs/licensing.md).
