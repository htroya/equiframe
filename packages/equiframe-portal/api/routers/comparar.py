"""
Endpoint de comparaciones entre motores usando EquiFrame como biblioteca.

Tres parejas de motores (Pandas→Polars, Pandas→DuckDB, Polars→DuckDB)
sobre tres familias de operación (ausencias_tipos, uniones, agregaciones).
Requiere: equiframe[pandas,polars,duckdb] en el venv de la VM.
"""
from __future__ import annotations

import tempfile
import time
import uuid
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd
import polars as pl
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import pyarrow as pa
import equiframe as ef
from equiframe.contracts import ColumnSpec, NullPolicy, StringType
from equiframe.r_review import RReviewOptions as _RReviewOptions

from api.config import DW_FILE, SNAPSHOT_ID  # noqa: E402

router = APIRouter(prefix="/comparaciones", tags=["comparaciones"])

VALID_PAREJAS   = {"pandas_polars", "pandas_duckdb", "polars_duckdb"}
VALID_FAMILIAS  = {"ausencias_tipos", "uniones", "agregaciones"}


class ComparacionParams(BaseModel):
    pareja:   str = "pandas_polars"
    familia:  str = "agregaciones"
    muestra:  int = 1000
    snapshot: str = SNAPSHOT_ID


# ── Consultas por familia ──────────────────────────────────────────────────

def _sql_ausencias_tipos(snapshot: str, limit: str) -> str:
    # award_id es necesario para clave compuesta ocid+award_id (ocid no es único)
    return f"""
        SELECT f.ocid, f.award_id, CAST(f.monto AS DOUBLE) AS monto, f.moneda,
               CAST(f.fecha_adjudicacion AS VARCHAR) AS fecha_adjudicacion,
               f.estado
        FROM fact_adjudicacion f
        WHERE f.snapshot_id = '{snapshot}'
        ORDER BY f.fact_id
        {limit}
    """


def _sql_uniones(snapshot: str, limit: str) -> str:
    # LEFT JOIN fact → dim_entidad; filas con entidad faltante quedan con NULL
    # award_id requerido: ocid no es único en fact_adjudicacion
    return f"""
        SELECT f.ocid, f.award_id, e.entidad_nombre, CAST(f.monto AS DOUBLE) AS monto
        FROM fact_adjudicacion f
        LEFT JOIN dim_entidad e ON f.entidad_surrogate_key = e.entidad_surrogate_key
        WHERE f.snapshot_id = '{snapshot}'
        ORDER BY f.fact_id
        {limit}
    """


def _sql_agregaciones(snapshot: str, limit: str) -> str:
    return f"""
        SELECT e.entidad_nombre AS entidad,
               CAST(SUM(f.monto) AS DOUBLE) AS monto_total,
               COUNT(*)                      AS n
        FROM fact_adjudicacion f
        JOIN dim_entidad e ON f.entidad_surrogate_key = e.entidad_surrogate_key
        WHERE f.snapshot_id = '{snapshot}'
        GROUP BY e.entidad_nombre
        ORDER BY e.entidad_nombre
        {limit}
    """


_SQL_BUILDERS = {
    "ausencias_tipos": _sql_ausencias_tipos,
    "uniones":         _sql_uniones,
    "agregaciones":    _sql_agregaciones,
}

_KEYS_FOR = {
    "ausencias_tipos": ["ocid", "award_id"],
    "uniones":         ["ocid", "award_id"],
    "agregaciones":    ["entidad"],
}


# ── Helpers de carga por motor ─────────────────────────────────────────────

def _load_pandas(sql: str) -> pd.DataFrame:
    con = duckdb.connect(str(DW_FILE), read_only=True)
    try:
        return con.execute(sql).df()
    finally:
        con.close()


def _load_polars(sql: str) -> pl.DataFrame:
    con = duckdb.connect(str(DW_FILE), read_only=True)
    try:
        return con.execute(sql).pl()
    finally:
        con.close()


def _load_duckdb_pandas(sql: str) -> pd.DataFrame:
    """
    Simula el motor DuckDB ejecutando la misma query en un DuckDB in-memory
    alimentado por el pandas DataFrame (round-trip pandas→duckdb→pandas).
    Revela diferencias de precisión y tipo que emergen en ese round-trip.
    """
    df_base = _load_pandas(sql)
    con_mem = duckdb.connect()
    con_mem.register("tbl", df_base)
    result = con_mem.execute("SELECT * FROM tbl").df()
    con_mem.close()
    return result


# ── Lógica principal ───────────────────────────────────────────────────────

def _run_comparison(pareja: str, familia: str, muestra: int, snapshot: str) -> dict:
    t0 = time.time()
    run_id = f"run-{snapshot}-{uuid.uuid4().hex[:8]}"
    limit  = f"LIMIT {muestra}" if muestra > 0 else ""

    sql    = _SQL_BUILDERS[familia](snapshot, limit)
    keys   = _KEYS_FOR[familia]

    # Cargar datos según la pareja de motores
    if pareja == "pandas_polars":
        left  = _load_pandas(sql)
        right = _load_polars(sql)
    elif pareja == "pandas_duckdb":
        left  = _load_pandas(sql)
        right = _load_duckdb_pandas(sql)
    else:  # polars_duckdb
        left  = _load_polars(sql)
        right = _load_pandas(sql)   # DuckDB result representado como pandas

    filas = len(left) if hasattr(left, "__len__") else muestra

    # Comparar con EquiFrame
    with tempfile.TemporaryDirectory(prefix="ef-cmp-") as work_dir:
        try:
            result = ef.diff(left, right, keys=keys, work_dir=Path(work_dir))
        except ef.CapabilityError as cap_err:
            if "null-only" not in str(cap_err):
                raise
            # Columna(s) completamente nulas: inferir contrato con ColumnSpec explícito
            ref = left if isinstance(left, pd.DataFrame) else left.to_pandas()
            arrow_schema = pa.Schema.from_pandas(ref).remove_metadata()
            null_cols = [f.name for f in arrow_schema if pa.types.is_null(f.type)]
            np_null = NullPolicy(representations=("null",))
            overrides = [
                ColumnSpec(name=c, logical_type=StringType(), nullable=True, null_policy=np_null)
                for c in null_cols
                if c not in keys
            ]
            contract = ef.infer_diff_contract(arrow_schema, keys=keys, column_overrides=overrides)
            result = ef.diff(left, right, contract=contract, work_dir=Path(work_dir))

        state       = result.state           # "equivalent" | "different" | "not_evaluable"
        counts      = result.counts
        diffs_raw   = list(ef.iter_differences(result.differences))

        # ── Componente R-review (revisión con R) ──────────────────────────────
        try:
            diff_contract = ef.read_diff_contract(result)
            r_opts = _RReviewOptions(timeout_seconds=20)
            r_res  = ef.review_with_r(
                left, right,
                contract=diff_contract.spec,
                comparison=result,
                options=r_opts,
            )
            if not r_res.complete and r_res.reason == "rscript_unavailable":
                comp_r_review = {
                    "estado":    "NO_DISPONIBLE",
                    "razon":     "Rscript no está instalado en la VM.",
                    "r_version": None,
                    "disponible": False,
                }
            elif r_res.complete:
                r_review_estado = "EQUIVALENTE" if r_res.state == "equivalent" else "DIVERGENCIA"
                comp_r_review = {
                    "estado":          r_review_estado,
                    "razon":           r_res.reason,
                    "r_version":       r_res.r_version,
                    "filas_coinciden": r_res.matched_rows,
                    "filas_no_coinciden": r_res.unmatched_rows,
                    "violaciones_contrato": r_res.contract_violations,
                    "disponible":      True,
                }
            else:
                comp_r_review = {
                    "estado":    "INCOMPLETO",
                    "razon":     r_res.reason,
                    "r_version": r_res.r_version,
                    "disponible": True,
                }
        except Exception as exc:
            razon = "rscript_unavailable"
            if hasattr(exc, "args") and exc.args:
                razon = str(exc.args[0])
            comp_r_review = {
                "estado":    "NO_DISPONIBLE",
                "razon":     razon,
                "r_version": None,
                "disponible": False,
            }

    t1 = time.time()

    # Mapear diferencias al formato del portal
    diffs_portal = []
    for d in diffs_raw[:20]:
        # Para diferencias de esquema, left/right contienen el tipo, no un valor
        if d.category == "schema":
            origen  = str(d.left[0])  if d.left  else "(izquierda)"
            destino = str(d.right[0]) if d.right else "(derecha)"
        else:
            origen  = str(d.left[0])  if d.left  else "—"
            destino = str(d.right[0]) if d.right else "—"
        diffs_portal.append({
            "clave":    str(d.key[0]) if d.key else "—",
            "campo":    d.column or "—",
            "tipo":     d.code,
            "categoria": d.category,
            "origen":   origen,
            "destino":  destino,
            "mensaje":  d.message,
        })

    # Resultado legible
    if state == "equivalent":
        resultado = "OK"
    elif state == "different":
        resultado = "DIVERGENCIA"
    else:
        resultado = "INCOMPLETO"

    advertencias = []
    if counts.contract_violations > 0:
        advertencias.append(
            f"{counts.contract_violations} violaciones de contrato detectadas."
        )

    pareja_label = (
        pareja
        .replace("pandas", "Pandas")
        .replace("polars", "Polars")
        .replace("duckdb", "DuckDB")
        .replace("_", "→")
    )

    # ── Componentes desglosados ────────────────────────────────────────────────
    diffs_contract = [d for d in diffs_raw if d.category == "contract"]
    comp_r = {
        "estado":      "ALERTA" if counts.contract_violations > 0 else "SIN_ALERTA",
        "violaciones": counts.contract_violations,
        "diferencias": len(diffs_contract),
    }
    comp_m = {
        "estado": "NO_EVALUADO",
        "razon":  "Isolation Forest requiere perfiles de ejecución (pipeline benchmark). ef.diff() compara DataFrames directamente.",
    }
    componentes = {"R": comp_r, "M": comp_m, "R_review": comp_r_review}

    return {
        "run_id":       run_id,
        "snapshot":     snapshot,
        "pareja":       pareja_label,
        "familia":      familia,
        "muestra":      muestra if muestra > 0 else filas,
        "filas":        filas,
        "resultado":    resultado,
        "diferencias":  len(diffs_raw),
        "filas_izq":    counts.left_rows,
        "filas_der":    counts.right_rows,
        "filas_match":  counts.matched_rows,
        "advertencias": advertencias,
        "diffs":        diffs_portal,
        "componentes":  componentes,
        "tiempo_s":     round(t1 - t0, 2),
        "fecha":        date.today().isoformat(),
        "equiframe_version": ef.__version__ if hasattr(ef, "__version__") else "0.15.8",
    }


# ── Endpoints ──────────────────────────────────────────────────────────────

@router.post("")
def ejecutar_comparacion(params: ComparacionParams):
    """Ejecuta una comparación entre dos motores usando EquiFrame."""
    if not DW_FILE.exists():
        raise HTTPException(
            status_code=503,
            detail={"error": "DW_NO_DISPONIBLE", "mensaje": str(DW_FILE)},
        )
    if params.pareja not in VALID_PAREJAS:
        raise HTTPException(status_code=400, detail=f"Pareja inválida: {params.pareja}")
    if params.familia not in VALID_FAMILIAS:
        raise HTTPException(status_code=400, detail=f"Familia inválida: {params.familia}")

    try:
        return _run_comparison(
            params.pareja, params.familia, params.muestra, params.snapshot
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/parejas")
def listar_parejas():
    """Lista las parejas de motores disponibles."""
    return [
        {"key": "pandas_polars",  "label": "Pandas → Polars",  "icono": "⚡"},
        {"key": "pandas_duckdb",  "label": "Pandas → DuckDB",  "icono": "🦆"},
        {"key": "polars_duckdb",  "label": "Polars → DuckDB",  "icono": "🔀"},
    ]
