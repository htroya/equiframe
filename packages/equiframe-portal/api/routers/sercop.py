"""
Endpoints SERCOP — consultan el DW DuckDB via DWReader.

Esquema real del DW de Jhair (24-Nov-2026):
    fact_adjudicacion(fact_id, snapshot_id, ocid, award_id,
        monto, moneda, estado, fecha_procedimiento, fecha_adjudicacion,
        entidad_surrogate_key, item_surrogate_key, fecha_surrogate_key)
    adjudicacion_proveedor(adjudicacion_proveedor_id, fact_id,
        proveedor_surrogate_key, proveedor_rol)   -- bridge table M:N
    dim_entidad(entidad_surrogate_key, entidad_id, entidad_nombre,
        entidad_tipo, entidad_ubicación)
    dim_proveedor(proveedor_surrogate_key, proveedor_id,
        proveedor_nombre, proveedor_tipo, proveedor_país)
    dim_fecha(fecha_surrogate_key, fecha, año, mes, día, trimestre)
    dim_item(item_surrogate_key, item_id, item_descripcion, item_unidad_medida)
"""
from __future__ import annotations

import re
from fastapi import APIRouter, HTTPException, Query
from typing import Optional
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "equiframe-data"))

from dw_access import DWReader          # noqa: E402
from api.config import DW_FILE, SNAPSHOT_ID, DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE  # noqa: E402

router = APIRouter(prefix="/sercop", tags=["sercop"])


def _records(df):
    """Convierte DataFrame (pandas o polars) a lista de dicts con NaN→null."""
    try:
        import polars as pl
        if isinstance(df, pl.DataFrame):
            df = df.to_pandas()
    except ImportError:
        pass
    return json.loads(df.to_json(orient='records', date_format='iso', default_handler=str))


# FROM base: fact + entidad (sin proveedor para evitar duplicar montos en M:N)
_FROM_BASE = """
    FROM fact_adjudicacion f
    JOIN dim_entidad e ON f.entidad_surrogate_key = e.entidad_surrogate_key
"""

# Subquery para obtener el primer proveedor de una adjudicacion
_PROVEEDOR_SQ = """(
    SELECT p.proveedor_nombre
    FROM adjudicacion_proveedor ap
    JOIN dim_proveedor p ON ap.proveedor_surrogate_key = p.proveedor_surrogate_key
    WHERE ap.fact_id = f.fact_id
    ORDER BY ap.adjudicacion_proveedor_id
    LIMIT 1
)"""


def _reader():
    if not DW_FILE.exists():
        raise HTTPException(
            status_code=503,
            detail={
                "error": "DW_NO_DISPONIBLE",
                "mensaje": f"El archivo DW no existe en '{DW_FILE}'. "
                           "Ejecutar el ETL para publicar el DuckDB.",
            }
        )
    return DWReader(DW_FILE)


# ── GET /snapshots ────────────────────────────────────────────────────────

@router.get("/snapshots")
def get_snapshots():
    """Lista de versiones del conjunto disponibles."""
    with _reader() as db:
        rows = db.query(
            "SELECT snapshot_id, MIN(fecha_adjudicacion) AS fecha_inicio, "
            "MAX(fecha_adjudicacion) AS fecha_fin, COUNT(*) AS registros "
            "FROM fact_adjudicacion GROUP BY snapshot_id ORDER BY snapshot_id DESC"
        )
    return _records(rows)


# ── GET /indicadores ──────────────────────────────────────────────────────

@router.get("/indicadores")
def get_indicadores(
    snapshot: str = Query(SNAPSHOT_ID, description="ID del snapshot"),
    periodo:  Optional[str] = Query(None,  description="Ej. 2025-Q1"),
    entidad:  Optional[str] = Query(None),
    moneda:   Optional[str] = Query(None, description="USD (default)"),
):
    where, params = _build_where(snapshot, periodo, entidad, moneda=moneda)
    # Para el subquery de proveedores se necesita duplicar params con aliases f2/e2
    where_inner, params_inner = _build_where(snapshot, periodo, entidad, moneda=moneda,
                                             _f="f2", _e="e2")
    sql = f"""
        SELECT
            COUNT(*)                                   AS total_adjudicaciones,
            SUM(f.monto)                               AS monto_total,
            COUNT(DISTINCT f.entidad_surrogate_key)    AS entidades_unicas,
            (SELECT COUNT(DISTINCT ap.proveedor_surrogate_key)
             FROM adjudicacion_proveedor ap
             JOIN fact_adjudicacion f2 ON ap.fact_id = f2.fact_id
             JOIN dim_entidad e2 ON f2.entidad_surrogate_key = e2.entidad_surrogate_key
             {where_inner}
            )                                          AS proveedores_unicos,
            ?                                          AS snapshot_id
        {_FROM_BASE}
        {where}
    """
    with _reader() as db:
        row = _records(db.query(sql, params_inner + params + [snapshot]))
    return row[0] if row else {}


# ── GET /serie-temporal ───────────────────────────────────────────────────

@router.get("/serie-temporal")
def get_serie_temporal(
    snapshot: str = Query(SNAPSHOT_ID),
    entidad:  Optional[str] = Query(None),
    moneda:   Optional[str] = Query(None),
):
    where, params = _build_where(snapshot, entidad=entidad, moneda=moneda)
    sql = f"""
        SELECT
            strftime(f.fecha_adjudicacion, '%Y-%m') AS mes,
            SUM(f.monto)                             AS monto,
            COUNT(*)                                 AS adjudicaciones
        {_FROM_BASE}
        {where}
        GROUP BY mes
        ORDER BY mes
    """
    with _reader() as db:
        rows = db.query(sql, params)
    return _records(rows)


# ── GET /entidades/top ────────────────────────────────────────────────────

@router.get("/entidades/top")
def get_top_entidades(
    snapshot: str = Query(SNAPSHOT_ID),
    limit:    int = Query(10, ge=1, le=50),
    moneda:   Optional[str] = Query(None),
):
    where, params = _build_where(snapshot, moneda=moneda)
    sql = f"""
        SELECT
            e.entidad_nombre    AS entidad,
            SUM(f.monto)        AS monto,
            COUNT(*)            AS adjudicaciones
        {_FROM_BASE}
        {where}
        GROUP BY e.entidad_surrogate_key, e.entidad_nombre
        ORDER BY monto DESC
        LIMIT {limit}
    """
    with _reader() as db:
        rows = db.query(sql, params)
    return _records(rows)


# ── GET /adjudicaciones ───────────────────────────────────────────────────

@router.get("/adjudicaciones")
def get_adjudicaciones(
    snapshot:  str = Query(SNAPSHOT_ID),
    periodo:   Optional[str] = Query(None),
    entidad:   Optional[str] = Query(None),
    estado:    Optional[str] = Query(None),
    modalidad: Optional[str] = Query(None),
    moneda:    Optional[str] = Query(None),
    page:      int = Query(0, ge=0),
    size:      int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
):
    where, params = _build_where(snapshot, periodo, entidad, estado, moneda=moneda)
    sql_count = f"SELECT COUNT(*) AS total {_FROM_BASE} {where}"
    sql_data  = f"""
        SELECT
            f.ocid,
            f.award_id,
            e.entidad_nombre             AS entidad,
            {_PROVEEDOR_SQ}              AS proveedor,
            f.monto,
            f.moneda,
            f.fecha_adjudicacion::TEXT   AS fecha,
            f.estado,
            NULL                         AS modalidad
        {_FROM_BASE}
        {where}
        ORDER BY f.fecha_adjudicacion DESC, f.ocid
        LIMIT {size} OFFSET {page * size}
    """
    with _reader() as db:
        total = _records(db.query(sql_count, params))[0]["total"]
        rows  = _records(db.query(sql_data, params))
    return {"total": total, "page": page, "size": size, "items": rows}


# ── GET /procedimientos ───────────────────────────────────────────────────

@router.get("/procedimientos")
def get_procedimientos(
    snapshot:  str = Query(SNAPSHOT_ID),
    periodo:   Optional[str] = Query(None),
    entidad:   Optional[str] = Query(None),
    estado:    Optional[str] = Query(None),
    modalidad: Optional[str] = Query(None),
    page:      int = Query(0, ge=0),
    size:      int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
):
    where, params = _build_where(snapshot, periodo, entidad, estado)
    sql_count = f"""
        SELECT COUNT(DISTINCT f.ocid) AS total
        FROM fact_adjudicacion f
        JOIN dim_entidad e ON f.entidad_surrogate_key = e.entidad_surrogate_key
        {where}
    """
    sql_data = f"""
        SELECT
            f.ocid,
            MIN(e.entidad_nombre)              AS entidad,
            MIN(di.item_descripcion)           AS objeto,
            NULL                               AS modalidad,
            SUM(f.monto)                       AS monto_referencial,
            MIN(f.fecha_procedimiento)::TEXT   AS fecha_publicacion,
            MAX(f.fecha_adjudicacion)::TEXT    AS fecha_adjudicacion,
            MIN(f.estado)                      AS estado,
            COUNT(*)                           AS n_adjudicaciones
        FROM fact_adjudicacion f
        JOIN dim_entidad e ON f.entidad_surrogate_key = e.entidad_surrogate_key
        LEFT JOIN dim_item di ON f.item_surrogate_key = di.item_surrogate_key
        {where}
        GROUP BY f.ocid
        ORDER BY MAX(f.fecha_adjudicacion) DESC, f.ocid
        LIMIT {size} OFFSET {page * size}
    """
    with _reader() as db:
        total = _records(db.query(sql_count, params))[0]["total"]
        rows  = _records(db.query(sql_data, params))
    return {"total": total, "page": page, "size": size, "items": rows}


# ── GET /montos-por-moneda ─────────────────────────────────────────────────

@router.get("/montos-por-moneda")
def get_montos_por_moneda(snapshot: str = Query(SNAPSHOT_ID)):
    sql = """
        WITH totales AS (
            SELECT SUM(monto) AS monto_global
            FROM fact_adjudicacion
            WHERE snapshot_id = ?
        )
        SELECT
            f.moneda                                              AS codigo,
            f.moneda                                              AS descripcion,
            SUM(f.monto)                                          AS monto_total,
            COUNT(*)                                              AS total_adjudicaciones,
            ROUND(SUM(f.monto) * 100.0 / MAX(t.monto_global), 4) AS porcentaje
        FROM fact_adjudicacion f, totales t
        WHERE f.snapshot_id = ? AND f.moneda IS NOT NULL
        GROUP BY f.moneda
        ORDER BY monto_total DESC
    """
    with _reader() as db:
        rows = db.query(sql, [snapshot, snapshot])
    return _records(rows)


# ── GET /adjudicacion/{ocid}/{award_id} ───────────────────────────────────

@router.get("/adjudicacion/{ocid}/{award_id}")
def get_adjudicacion(ocid: str, award_id: str, snapshot: str = Query(SNAPSHOT_ID)):
    sql = f"""
        SELECT
            f.snapshot_id,
            f.ocid,
            f.award_id,
            e.entidad_nombre             AS entidad,
            {_PROVEEDOR_SQ}              AS proveedor,
            f.monto,
            f.moneda,
            f.fecha_adjudicacion::TEXT   AS fecha,
            f.estado,
            NULL                         AS modalidad
        {_FROM_BASE}
        WHERE f.snapshot_id = ? AND f.ocid = ? AND f.award_id = ?
    """
    with _reader() as db:
        rows = _records(db.query(sql, [snapshot, ocid, award_id]))
    if not rows:
        raise HTTPException(status_code=404, detail="Adjudicación no encontrada")
    return rows[0]


# ── Helpers ───────────────────────────────────────────────────────────────

def _build_where(
    snapshot:  str,
    periodo:   Optional[str] = None,
    entidad:   Optional[str] = None,
    estado:    Optional[str] = None,
    modalidad: Optional[str] = None,
    moneda:    Optional[str] = None,
    _f:        str = "f",
    _e:        str = "e",
) -> tuple[str, list]:
    """
    Construye cláusula WHERE con placeholders ? para evitar inyección SQL.
    _f/_e permiten usar aliases distintos (f2/e2) en subqueries de indicadores.
    """
    conds  = [f"{_f}.snapshot_id = ?"]
    params: list = [snapshot]

    if periodo:
        if not re.match(r'^\d{4}-Q[1-4]$', periodo):
            raise HTTPException(
                status_code=422,
                detail="periodo debe tener formato YYYY-Q# (ej. 2025-Q1)"
            )
        q_map = {"Q1": ("01", "03"), "Q2": ("04", "06"),
                 "Q3": ("07", "09"), "Q4": ("10", "12")}
        year, q = periodo.split("-")
        m1, m2 = q_map[q]
        conds.append(f"{_f}.fecha_adjudicacion BETWEEN ? AND ?")
        params.extend([f"{year}-{m1}-01", f"{year}-{m2}-30"])

    if entidad:
        conds.append(f"{_e}.entidad_nombre = ?")
        params.append(entidad)

    if estado:
        conds.append(f"{_f}.estado = ?")
        params.append(estado)

    if moneda:
        conds.append(f"{_f}.moneda = ?")
        params.append(moneda)

    return ("WHERE " + " AND ".join(conds), params)
