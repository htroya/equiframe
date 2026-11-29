"""Evaluate missingness/type preservation and joins on reserved SERCOP fragments."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from importlib.metadata import version
from itertools import combinations
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import polars as pl
import pyarrow as pa
from run import digest, metrics
from runtime_receipt import receipt

import equiframe as ef

SNAPSHOT = "20261012-v1"
SOURCE_MANIFEST = "712022f8470428f25fa12b307e301ad6ef6fb0f9c59634ab8b90569380ac279c"
WHEEL = "5fefa27b8f6ba00d56d54881fab88ab2f254fd7261e0a74331d24642fc1806c1"
EXPECTED_COUNTS = {"training": 23726, "calibration": 4703, "test": 4949}
QUOTAS = {"training": 32, "calibration": 24, "test": 24}
FAMILIES: tuple[ef.Family, ...] = ("nulls_types", "joins")
ENGINES: tuple[ef.Engine, ...] = ("pandas", "polars", "duckdb")
FAULTS = {
    "nulls_types": ("omit_award", "null_amount", "extra_cent"),
    "joins": ("omit_supplier", "duplicate_supplier", "wrong_supplier"),
}
KEYS = ("ocid", "release_id", "award_id")
TEXT = ("snapshot_id", *KEYS, "buyer", "currency", "award_date")
FACTS = pa.schema(
    [(field, pa.string()) for field in TEXT]
    + [("amount", pa.decimal128(18, 2)), ("sequence", pa.int64())]
)
SUPPLIERS = pa.schema(
    [(field, pa.string()) for field in (*KEYS, "supplier")] + [("sequence", pa.int64())]
)
OUTPUT = {
    "nulls_types": FACTS.remove(FACTS.get_field_index("sequence")),
    "joins": FACTS.remove(FACTS.get_field_index("sequence")).append(
        pa.field("supplier", pa.string())
    ),
}
FAULT_SUPPLIER = "equiframe:controlled-foreign-supplier"


def sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def file_sha(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def publish(path: Path, value: Any) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")


def rows(directory: Path, name: str) -> Iterator[dict[str, str]]:
    with (directory / f"{name}_2025.csv").open(encoding="utf-8-sig", newline="") as source:
        yield from csv.DictReader(source)


def key(row: dict[str, Any]) -> tuple[str, ...]:
    return tuple(row[item] for item in KEYS)


def partition(buyer: str) -> str:
    n = int(sha("equiframe-thesis-v1:" + buyer), 16) % 100
    return "training" if n < 70 else "calibration" if n < 85 else "test"


def load_cohort(directory: Path) -> tuple[dict[str, list], dict[str, list], dict[str, str], dict]:
    manifest = directory / "manifest.json"
    if file_sha(manifest) != SOURCE_MANIFEST:
        raise ValueError("Unexpected corpus manifest")
    inventory = {row["file"]: row["sha256"] for row in json.loads(manifest.read_bytes())["files"]}
    source_hashes = {}
    for name in ("releases", "awards", "suppliers"):
        filename = f"{name}_2025.csv"
        checksum = file_sha(directory / filename)
        if checksum != inventory[f"dataset/anual/csv/{filename}"]:
            raise ValueError(f"Unexpected source hash for {filename}")
        source_hashes[filename] = checksum

    zone = ZoneInfo("America/Guayaquil")
    releases = {}
    for row in rows(directory, "releases"):
        time = datetime.fromisoformat(row["date"].replace("Z", "+00:00"))
        if time.tzinfo is None:
            raise ValueError("A release date has no time zone")
        if time.astimezone(zone).year == 2025:
            releases[(row["ocid"], row["id"])] = row["buyer_id"]

    facts: dict[str, list] = defaultdict(list)
    buyers = {}
    keys = set()
    for row in rows(directory, "awards"):
        ocid, release = row["ocid"], row["release_id"]
        if (ocid, release) not in releases:
            continue
        buyer = releases[(ocid, release)]
        if buyers.setdefault(ocid, buyer) != buyer:
            raise ValueError("A procedure spans buyers. Reconstruct connected components first.")
        amount = Decimal(row["amount"]) if row["amount"] else None
        record = {
            "snapshot_id": SNAPSHOT,
            "ocid": ocid,
            "release_id": release,
            "award_id": row["id"],
            "buyer": buyer,
            "currency": row["currency"] or None,
            "award_date": row["date"] or None,
            "amount": amount,
        }
        business_key = key(record)
        if not all(business_key) or business_key in keys:
            raise ValueError("Incomplete or repeated award key")
        keys.add(business_key)
        facts[ocid].append(record)
    if (len(facts), len(keys)) != (168800, 169528):
        raise ValueError("The reconstruction does not match the thesis cohort")

    suppliers: dict[str, list] = defaultdict(list)
    for row in rows(directory, "suppliers"):
        if key(row) not in keys:
            continue
        value = row["id"] or None
        if value == FAULT_SUPPLIER:
            raise ValueError("The controlled value collides with the source")
        suppliers[row["ocid"]].append({**{field: row[field] for field in KEYS}, "supplier": value})
    return facts, suppliers, buyers, source_hashes


def select_fragments(facts: dict, suppliers: dict, buyers: dict) -> dict:
    selected = {}
    for split, quota in QUOTAS.items():
        membership = sorted(
            {buyer for buyer in buyers.values() if partition(buyer) == split},
            key=lambda buyer: sha("equiframe-analysis-v1:" + buyer),
        )
        group_for = {buyer: i // 5 for i, buyer in enumerate(membership)}
        groups: dict[int, list] = defaultdict(list)
        for ocid, buyer in buyers.items():
            if buyer in group_for:
                groups[group_for[buyer]].append(ocid)
        count = 0
        eligible = {}
        for group, procedures in groups.items():
            procedures.sort(key=lambda ocid: sha("equiframe-fragment-v1:" + ocid))
            fragments = [procedures[i : i + 5] for i in range(0, len(procedures) - 4, 5)]
            count += len(fragments)
            candidates = [
                fragment
                for fragment in fragments
                if split != "test"
                or (
                    any(row["amount"] is not None for ocid in fragment for row in facts[ocid])
                    and any(row["supplier"] for ocid in fragment for row in suppliers.get(ocid, ()))
                )
            ]
            if candidates:
                eligible[group] = min(
                    candidates,
                    key=lambda fragment: sha("equiframe-reserved-0160:" + digest(fragment)),
                )
        if count != EXPECTED_COUNTS[split]:
            raise ValueError(
                f"{split}: {count} reconstructed fragments, expected {EXPECTED_COUNTS[split]}"
            )
        chosen = sorted(eligible, key=lambda group: sha(f"equiframe-reserved-0160:{split}:{group}"))
        if len(chosen) < quota:
            raise ValueError(f"{split}: too few independent groups for the declared quota")
        selected[split] = [(group, eligible[group]) for group in chosen[:quota]]
    sets = [{buyers[ocid] for _, group in selected[split] for ocid in group} for split in QUOTAS]
    if any(a & b for a, b in combinations(sets, 2)):
        raise ValueError("A buyer crosses partitions")
    return selected


def table_spec(name: str, schema: pa.Schema) -> ef.TableSpec:
    columns = []
    for field in schema:
        logical_type = (
            ef.DecimalType(precision=18, scale=2)
            if pa.types.is_decimal(field.type)
            else ef.IntegerType(bits=64, signed=True)
            if pa.types.is_integer(field.type)
            else ef.StringType()
        )
        columns.append(
            ef.ColumnSpec(
                name=field.name,
                logical_type=logical_type,
                nullable=field.name not in (*KEYS, "sequence"),
                null_policy=ef.NullPolicy(representations=("null",)),
                numeric_policy=ef.NumericPolicy(
                    comparison="exact",
                    unit="source_currency" if field.name == "amount" else "ordinal",
                )
                if pa.types.is_decimal(field.type) or pa.types.is_integer(field.type)
                else None,
            )
        )
    return ef.TableSpec(
        name=name,
        schema_spec=ef.TableSchema(
            columns=tuple(columns), keys=(), multiplicity="preserve", order=ef.IgnoredOrder()
        ),
    )


def specs(family: ef.Family) -> tuple[ef.Contract, ef.ProfileSpec]:
    inputs = [table_spec("facts", FACTS)]
    features = [
        ef.ProfileFeature(name="rows", metric="log_filas", table="result"),
        ef.ProfileFeature(
            name="missing_amount", metric="tasa_nulos", table="result", columns=("amount",)
        ),
    ]
    if family == "joins":
        inputs.append(table_spec("suppliers", SUPPLIERS))
        features.extend(
            (
                ef.ProfileFeature(
                    name="output_input",
                    metric="razon_salida_entrada",
                    table="result",
                    denominator_table="facts",
                ),
                ef.ProfileFeature(
                    name="unmatched",
                    metric="claves_sin_pareja",
                    table="facts",
                    columns=KEYS,
                    right_table="suppliers",
                    right_columns=KEYS,
                    null_matches="never",
                ),
            )
        )
    contract = ef.Contract(
        schema_version="1.0",
        contract_id=f"sercop.reserved.{family}",
        revision=1,
        family=family,
        inputs=tuple(inputs),
        output=table_spec("result", OUTPUT[family]),
        preconditions=(),
        rules=(),
    )
    return contract, ef.ProfileSpec(family=family, features=tuple(features))


def prepare(procedures: list[str], facts: dict, suppliers: dict) -> tuple[list, list]:
    left = sorted((row for ocid in procedures for row in facts[ocid]), key=key)
    sequence = {key(row): i for i, row in enumerate(left)}
    return (
        [dict(row, sequence=i) for i, row in enumerate(left)],
        [
            dict(row, sequence=sequence[key(row)])
            for ocid in procedures
            for row in suppliers.get(ocid, ())
        ],
    )


def expected(family: ef.Family, facts: list, suppliers: list) -> list:
    if family == "nulls_types":
        return [{column: row[column] for column in OUTPUT[family].names} for row in facts]
    lookup: dict[tuple, list] = defaultdict(list)
    for row in suppliers:
        lookup[key(row)].append(row["supplier"])
    return [
        {**{column: row[column] for column in OUTPUT["nulls_types"].names}, "supplier": value}
        for row in facts
        for value in lookup.get(key(row), [None])
    ]


def transformations(family: ef.Family, fault: str, amount_row: int, link_row: int):
    columns = OUTPUT[family].names
    decimal_type = pl.Decimal(18, 2)
    one_cent = Decimal("0.01")

    def pandas(tables: Any, _context: Any) -> Any:
        out = tables["facts"].copy()
        if family == "nulls_types":
            if fault == "omit_award":
                out = out.loc[out.sequence != 0]
            elif fault == "null_amount":
                out.loc[out.sequence == amount_row, "amount"] = None
            elif fault == "extra_cent":
                mask = out.sequence == amount_row
                out.loc[mask, "amount"] = out.loc[mask, "amount"] + one_cent
        else:
            right = tables["suppliers"].copy()
            mask = right.sequence == link_row
            if fault == "omit_supplier":
                right = right.loc[~mask]
            elif fault == "duplicate_supplier":
                right = pd.concat([right, right.loc[mask]], ignore_index=True)
            elif fault == "wrong_supplier":
                right.loc[mask, "supplier"] = FAULT_SUPPLIER
            out = out.merge(right.drop(columns=["sequence"]), on=list(KEYS), how="left", sort=False)
        return out[columns]

    def polars(tables: Any, _context: Any) -> Any:
        out = tables["facts"].lazy()
        if family == "nulls_types":
            if fault == "omit_award":
                out = out.filter(pl.col("sequence") != 0)
            elif fault in ("null_amount", "extra_cent"):
                replacement = (
                    pl.lit(None)
                    if fault == "null_amount"
                    else pl.col("amount") + pl.lit(one_cent, dtype=decimal_type)
                )
                out = out.with_columns(
                    pl.when(pl.col("sequence") == amount_row)
                    .then(replacement)
                    .otherwise(pl.col("amount"))
                    .cast(decimal_type)
                    .alias("amount")
                )
        else:
            right = tables["suppliers"].lazy()
            mask = pl.col("sequence") == link_row
            if fault == "omit_supplier":
                right = right.filter(~mask)
            elif fault == "duplicate_supplier":
                right = pl.concat([right, right.filter(mask)])
            elif fault == "wrong_supplier":
                right = right.with_columns(
                    pl.when(mask)
                    .then(pl.lit(FAULT_SUPPLIER))
                    .otherwise(pl.col("supplier"))
                    .alias("supplier")
                )
            out = out.join(right.drop("sequence"), on=list(KEYS), how="left", nulls_equal=False)
        return out.select(columns)

    if family == "nulls_types":
        sql_columns = columns.copy()
        if fault in ("null_amount", "extra_cent"):
            value = "NULL" if fault == "null_amount" else "amount + 0.01"
            sql_columns[sql_columns.index("amount")] = (
                f"CAST(CASE WHEN sequence={amount_row} THEN {value} ELSE amount END "
                "AS DECIMAL(18,2)) AS amount"
            )
        sql = "SELECT " + ", ".join(sql_columns) + " FROM facts"
        if fault == "omit_award":
            sql += " WHERE sequence <> 0"
    else:
        supplier_query = "SELECT * FROM suppliers"
        value = "s.supplier"
        if fault == "omit_supplier":
            supplier_query += f" WHERE sequence <> {link_row}"
        elif fault == "duplicate_supplier":
            supplier_query += f" UNION ALL SELECT * FROM suppliers WHERE sequence = {link_row}"
        elif fault == "wrong_supplier":
            value = f"CASE WHEN f.sequence={link_row} THEN '{FAULT_SUPPLIER}' ELSE s.supplier END"
        sql = (
            f"WITH rhs AS ({supplier_query}) SELECT "
            + ", ".join(f"f.{column}" for column in OUTPUT["nulls_types"].names)
            + f", {value} AS supplier FROM facts f LEFT JOIN rhs s ON "
            + " AND ".join(f"f.{name}=s.{name}" for name in KEYS)
        )
    found = ef.TransformationRegistry()
    found.register(ef.PandasTransformation("reserved", pandas, "1"))
    found.register(ef.PolarsTransformation("reserved", polars, "1"))
    found.register(ef.DuckDBTransformation("reserved", sql, "1"))
    return found


def signatures(family: ef.Family, rows_: list) -> Counter:
    return Counter(tuple(row[name] for name in OUTPUT[family].names) for row in rows_)


def measure(family: ef.Family, contract, spec, engine, registry, tables, expected_rows, temp):
    execution = ef.execute(
        ef.ExecutionPlan(contract=contract, engine=engine, transformation_id="reserved"),
        source=ef.LocalDataSource({name: ef.ArrowInput(table) for name, table in tables.items()}),
        registry=registry,
        work_dir=temp / "execution",
    )
    if execution.state != "completed" or execution.output is None:
        raise ValueError(f"{family}/{engine}: unsuccessful native execution ({execution.problem})")
    result = ef.read_table(execution.output.data).to_pylist()
    actual = signatures(family, result)
    alert = len(result) != len(expected_rows)
    if family == "nulls_types":
        alert |= sum(row["amount"] is None for row in result) != sum(
            row["amount"] is None for row in expected_rows
        )
    profile = ef.profile_execution(execution, spec=spec, work_dir=temp / "profile")
    if not profile.complete:
        raise ValueError(f"{family}/{engine}: incomplete profile")
    return actual, profile.vector, "alert" if alert else "no_alert"


def decisions(predictor, vectors, rows_):
    for name, column in (("isolation_forest", "m"), ("mad", "b")):
        report = ef.detect_component(predictor, tuple(vectors), method=name)
        for row, output in zip(rows_, report.decisions, strict=True):
            row[column] = output.result.decision
            row[f"{column}_score"] = output.score
    for row in rows_:
        row["h"] = "alert" if "alert" in (row["r"], row["m"]) else row["m"]


def run(source: Path, wheel: Path, output: Path) -> None:
    identity = receipt(wheel)
    if identity["version"] != "0.15.8" or identity["wheel_sha256"] != WHEEL:
        raise ValueError("Use the installed published EquiFrame 0.15.8 wheel")
    facts, suppliers, buyers, hashes = load_cohort(source)
    selection = select_fragments(facts, suppliers, buyers)
    output.mkdir(parents=True, exist_ok=False)
    frozen = {
        "scope": "Complementary reserved-partition experiment on two five-procedure families",
        "source_sha256": hashes,
        "manifest_sha256": SOURCE_MANIFEST,
        "software": {key: identity[key] for key in ("version", "wheel_sha256", "files_checked")},
        "dependencies": {
            name: version(name)
            for name in ("numpy", "scikit-learn", "pandas", "polars", "duckdb", "pyarrow")
        },
        "platform": platform.platform(),
        "script_sha256": file_sha(Path(__file__)),
        "census": EXPECTED_COUNTS,
        "selection": {
            phase: [{"group": group, "fragment_sha256": digest(ids)} for group, ids in entries]
            for phase, entries in selection.items()
        },
        "faults": FAULTS,
        "rules": "Preserve row counts and, for nulls_types, the count of absent amounts.",
        "reference": "Typed row multiset. Independent Python join on the compound source key.",
        "profile": {name: specs(name)[1].model_dump(mode="json") for name in FAMILIES},
        "fit": {"seed": 20261117, "trees": 200, "max_samples": 256, "alpha": "0.05"},
        "timing_and_reviews": "No comparative timing inference or human review in this experiment.",
    }
    publish(output / "protocol.json", frozen)
    print(f"Frozen protocol {file_sha(output / 'protocol.json')}", flush=True)
    results = {}
    for family in FAMILIES:
        contract, spec = specs(family)
        profiles: dict[str, list] = defaultdict(list)
        baseline = {}
        for phase in ("training", "calibration"):
            for _group, ids in selection[phase]:
                a, s = prepare(ids, facts, suppliers)
                gold = expected(family, a, s)
                tables = {"facts": pa.Table.from_pylist(a, schema=FACTS)}
                if family == "joins":
                    tables["suppliers"] = pa.Table.from_pylist(s, schema=SUPPLIERS)
                with tempfile.TemporaryDirectory(prefix="case-", dir=output) as work:
                    actual, vector, rule = measure(
                        family,
                        contract,
                        spec,
                        "pandas",
                        transformations(family, "normal", 0, 0),
                        tables,
                        gold,
                        Path(work),
                    )
                if actual != signatures(family, gold) or rule != "no_alert":
                    raise ValueError(
                        f"{family}/{phase}: a normal execution disagrees with the reference"
                    )
                profiles[phase].append(vector)
            baseline[phase] = len(
                {
                    digest([(item.state, item.value) for item in vec.observations])
                    for vec in profiles[phase]
                }
            )
            print(f"{family}: {phase}, {len(profiles[phase])} checked normal lots", flush=True)
        fit = ef.fit_detectors(
            ef.NormalTrainingProfiles(
                purpose="normal_training",
                selection_manifest_sha256=digest(frozen["selection"]["training"]),
                profiles=tuple(profiles["training"]),
            ),
            spec=spec,
            config=ef.IsolationForestConfig(
                random_state=20261117, n_estimators=200, max_samples=256
            ),
            support=ef.DetectorSupport(
                min_training_rows=QUOTAS["training"],
                min_calibration_rows=QUOTAS["calibration"],
                rationale="Prespecified normal-group quotas; report degeneracy explicitly.",
            ),
        )
        bundle = ef.calibrate_detectors(
            fit,
            ef.NormalCalibrationProfiles(
                purpose="normal_calibration",
                selection_manifest_sha256=digest(frozen["selection"]["calibration"]),
                profiles=tuple(profiles["calibration"]),
            ),
            alpha="0.05",
        )
        evidence = []
        test_vectors = []
        for i, (group, ids) in enumerate(selection["test"], 1):
            a, s = prepare(ids, facts, suppliers)
            gold = expected(family, a, s)
            reference = signatures(family, gold)
            tables = {"facts": pa.Table.from_pylist(a, schema=FACTS)}
            if family == "joins":
                tables["suppliers"] = pa.Table.from_pylist(s, schema=SUPPLIERS)
            complete = {}
            for fault in ("normal", *FAULTS[family]):
                transforms = transformations(
                    family,
                    fault,
                    next(row["sequence"] for row in a if row["amount"] is not None),
                    min(row["sequence"] for row in s if row["supplier"]),
                )
                native = {}
                with tempfile.TemporaryDirectory(prefix="case-", dir=output) as work:
                    for engine in ENGINES:
                        native[engine] = measure(
                            family,
                            contract,
                            spec,
                            engine,
                            transforms,
                            tables,
                            gold,
                            Path(work) / engine,
                        )
                if fault == "normal":
                    complete = native
                actual, vector, rule = native["pandas"]
                divergent = actual != reference
                if divergent != (fault != "normal"):
                    raise ValueError(
                        f"{family}/{fault}: ineffective fault or incorrect normal output"
                    )
                if any(
                    test[0] != actual or test[1] != vector or test[2] != rule
                    for test in native.values()
                ):
                    raise ValueError(f"{family}/{fault}: cross-engine disagreement")
                paired = {
                    f"{left}/{right}": complete[left][0] != native[right][0]
                    for left, right in combinations(ENGINES, 2)
                }
                if any(value != divergent for value in paired.values()):
                    raise ValueError(
                        f"{family}/{fault}: cross-engine comparison disagrees with the reference"
                    )
                test_vectors.append(vector)
                evidence.append(
                    {
                        "group": group,
                        "fragment_sha256": digest(ids),
                        "fault": fault,
                        "divergent": divergent,
                        "r": rule,
                        "pairs": paired,
                        "profile_sha256": digest(vector.model_dump(mode="json")),
                    }
                )
            if i % 4 == 0:
                print(f"{family}: {i}/{QUOTAS['test']} held-out groups", flush=True)
        decisions(bundle, test_vectors, evidence)
        paired = [x for x in evidence if x["m"] != "not_evaluable"]
        results[family] = {
            "distinct_normal_profiles": baseline,
            "detectors": {
                "m": {"state": bundle.m.state, "threshold": bundle.m.threshold},
                "b": {"state": bundle.b.state, "threshold": bundle.b.threshold},
            },
            "metrics": {name: metrics(evidence, name) for name in ("r", "m", "b", "h")},
            "common_evaluable": {name: metrics(paired, name) for name in ("r", "h")},
            "by_fault": {
                fault: {
                    name: metrics([x for x in evidence if x["fault"] == fault], name)
                    for name in ("r", "m", "b", "h")
                }
                for fault in ("normal", *FAULTS[family])
            },
            "native_executions": QUOTAS["training"]
            + QUOTAS["calibration"]
            + len(evidence) * len(ENGINES),
            "unique_test_cases": len(evidence),
            "pairwise_checks": len(evidence) * 3,
            "cases": evidence,
        }
        publish(output / f"{family}.json", results[family])
    publish(
        output / "report.json",
        {"protocol_sha256": file_sha(output / "protocol.json"), "results": results},
    )


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "wheel", "output"):
        cli.add_argument(f"--{name}", required=True, type=Path)
    args = cli.parse_args()
    run(args.source, args.wheel, args.output)


if __name__ == "__main__":
    main()
