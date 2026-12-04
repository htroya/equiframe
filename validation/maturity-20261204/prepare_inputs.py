"""Make typed, time-separated acceptance inputs from the three pinned public sources."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq

PHASES = ("train", "calibration", "holdout")
CAP = 8192
PINNED_SERCOP = {
    "awards_2025.parquet": "78936d1cb60e581638f1f2ee4c9328e584e7b59db76366dd78aa7f61b8652741",
    "releases_2025.parquet": "d2f17dccb473a58ef7bf88e25304d127a8f976aa0c60f01762b538aaee0a62b8",
}
NYC_PHASES = {
    "train": (date(2015, 6, 1), date(2015, 9, 1)),
    "calibration": (date(2015, 9, 1), date(2016, 1, 1)),
    "holdout": (date(2016, 5, 1), date(2017, 1, 1)),
}


def stream_sha256(stream):
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def sha256(path):
    with path.open("rb") as stream:
        return stream_sha256(stream)


def phase(month):
    return "train" if month <= 6 else "calibration" if month <= 9 else "holdout"


def select(rows, unit):
    """Select whole business units by a fixed content-independent ordering."""
    grouped = defaultdict(list)
    for row in rows:
        grouped[row[unit]].append(row)
    order = sorted(grouped, key=lambda key: hashlib.sha256(str(key).encode()).digest())
    selected = []
    for key in order:
        records = grouped[key]
        if len(selected) + len(records) <= CAP:
            selected.extend(records)
        if len(selected) == CAP:
            break
    return selected


def inventory(raw):
    partitions = {}
    observed = set()
    for part, (lower, upper) in NYC_PHASES.items():
        result = []
        with (raw / f"trees_{part}.csv").open(encoding="utf-8-sig", newline="") as stream:
            for item in csv.DictReader(stream):
                day = date.fromisoformat(item["created_at"][:10])
                if not lower <= day < upper:
                    continue
                key = int(item["tree_id"])
                if key in observed:
                    raise ValueError("Duplicate inventory key across source partitions")
                observed.add(key)
                result.append(
                    {
                        "tree_id": key,
                        "survey_day": day,
                        "borough": int(item["borocode"]),
                        "species": item["spc_latin"] or None,
                        "diameter": int(item["tree_dbh"]) if item["tree_dbh"] else None,
                        "status": item["status"] or None,
                    }
                )
        partitions[part] = result
    schema = pa.schema(
        [
            ("tree_id", pa.int64()),
            ("survey_day", pa.date32()),
            ("borough", pa.int64()),
            ("species", pa.string()),
            ("diameter", pa.int64()),
            ("status", pa.string()),
        ]
    )
    return partitions, schema, "tree_id", {"read_unique_rows_in_date_windows": len(observed)}


def sales(path):
    from openpyxl import load_workbook

    raw = defaultdict(list)
    invoices = {}
    stats = Counter()
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        (sheet,) = book.worksheets
        records = iter(sheet.values)
        fields = next(records)
        assert fields == (
            "InvoiceNo",
            "StockCode",
            "Description",
            "Quantity",
            "InvoiceDate",
            "UnitPrice",
            "CustomerID",
            "Country",
        )
        for row_id, row in enumerate(records, 2):
            invoice, product, _, qty, timestamp, price, _, country = row
            if (
                invoice is None
                or product is None
                or qty is None
                or price is None
                or country is None
            ):
                stats["missing_required_facts"] += 1
                continue
            if not isinstance(timestamp, datetime) or timestamp.year != 2011:
                stats["outside_2011"] += 1
                continue
            ticks = Decimal(str(price)) * 10_000
            if not ticks.is_finite() or ticks != ticks.to_integral_value():
                stats["price_outside_exact_4_decimal_scale"] += 1
                continue
            selected = phase(timestamp.month)
            invoice = str(invoice)
            invoices.setdefault(invoice, set()).add(selected)
            raw[selected].append(
                {
                    "row_id": row_id,
                    "invoice": invoice,
                    "product": str(product),
                    "country": country,
                    "day": timestamp.date(),
                    "quantity": int(qty),
                    "unit_ticks": int(ticks),
                }
            )
    finally:
        book.close()
    for part, rows in raw.items():
        raw[part] = [row for row in rows if len(invoices[row["invoice"]]) == 1]
        stats["cross_partition_invoice_rows"] += len(rows) - len(raw[part])
    schema = pa.schema(
        [
            ("row_id", pa.int64()),
            ("invoice", pa.string()),
            ("product", pa.string()),
            ("country", pa.string()),
            ("day", pa.date32()),
            ("quantity", pa.int64()),
            ("unit_ticks", pa.int64()),
        ]
    )
    return raw, schema, "invoice", dict(stats)


def procurement(root):
    parts_by_procedure = defaultdict(set)
    releases = {}
    local_zone = ZoneInfo("America/Guayaquil")
    for row in pq.read_table(
        root / "releases_2025.parquet", columns=["ocid", "id", "buyer_id", "date"]
    ).to_pylist():
        time = datetime.fromisoformat(row["date"]).astimezone(local_zone)
        if time.year == 2025:
            releases[row["ocid"], row["id"]] = (time.date(), row["buyer_id"] or None)
            parts_by_procedure[row["ocid"]].add(phase(time.month))
    partitions = defaultdict(list)
    stats = Counter()
    seen = set()
    for row in pq.read_table(
        root / "awards_2025.parquet", columns=["ocid", "release_id", "id", "amount", "currency"]
    ).to_pylist():
        release = releases.get((row["ocid"], row["release_id"]))
        if release is None:
            stats["outside_2025_local"] += 1
            continue
        if len(parts_by_procedure[row["ocid"]]) != 1:
            stats["cross_partition_procedure"] += 1
            continue
        key = (row["ocid"], row["id"])
        if key in seen:
            raise ValueError("Duplicate procurement key in the source snapshot")
        seen.add(key)
        day, buyer = release
        amount = Decimal(row["amount"]) if row["amount"] else None
        if amount is not None and (
            not amount.is_finite() or amount != amount.quantize(Decimal("0.01"))
        ):
            stats["amount_outside_exact_cent_scale"] += 1
            continue
        partitions[phase(day.month)].append(
            {
                "ocid": row["ocid"],
                "award_id": row["id"],
                "day": day,
                "buyer": buyer,
                "currency": row["currency"] or None,
                "amount": amount,
            }
        )
    schema = pa.schema(
        [
            ("ocid", pa.string()),
            ("award_id", pa.string()),
            ("day", pa.date32()),
            ("buyer", pa.string()),
            ("currency", pa.string()),
            ("amount", pa.decimal128(22, 2)),
        ]
    )
    return partitions, schema, "ocid", dict(stats)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--downloads", type=Path, required=True)
    parser.add_argument("--retail-xlsx", type=Path, required=True)
    parser.add_argument("--sercop-parquet", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sources = json.loads((args.downloads / "sources.json").read_bytes())
    for name in ("retail.zip", "trees_train.csv", "trees_calibration.csv", "trees_holdout.csv"):
        if sha256(args.downloads / name) != sources[name]["sha256"]:
            raise ValueError(f"Downloaded source differs from the recorded digest: {name}")
    with zipfile.ZipFile(args.downloads / "retail.zip") as archive:
        (member,) = (item for item in archive.namelist() if item.lower().endswith(".xlsx"))
        with archive.open(member) as stream:
            if stream_sha256(stream) != sha256(args.retail_xlsx):
                raise ValueError("The selected workbook differs from the pinned archive")
    for name, expected in PINNED_SERCOP.items():
        if sha256(args.sercop_parquet / name) != expected:
            raise ValueError(f"SERCOP source differs from the pinned export: {name}")
    args.output.mkdir(exist_ok=False)
    manifest = {
        "inputs": sources,
        "procurement_parquet": PINNED_SERCOP,
        "fixtures": {},
    }
    for name, (partitions, schema, unit, stats) in (
        ("procurement", procurement(args.sercop_parquet)),
        ("sales", sales(args.retail_xlsx)),
        ("inventory", inventory(args.downloads)),
    ):
        units = set()
        entry = manifest["fixtures"][name] = {"partition_unit": unit, "source_exclusions": stats}
        for part in PHASES:
            selected = select(partitions[part], unit)
            selected_units = {row[unit] for row in selected}
            if units & selected_units or len(selected) < 1024:
                raise ValueError(f"Insufficient disjoint data for {name}/{part}")
            units.update(selected_units)
            path = args.output / f"{name}_{part}.parquet"
            table = pa.Table.from_pylist(selected, schema=schema)
            pq.write_table(table, path)
            entry[part] = {
                "rows": len(selected),
                "units": len(selected_units),
                "sha256": sha256(path),
            }
            print(name, part, len(selected), flush=True)
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
