"""Evaluate the technical and model promotion criteria from saved acceptance receipts."""

from __future__ import annotations

import argparse
import json
import statistics
from itertools import permutations, product
from pathlib import Path

DOMAINS = ("procurement", "sales", "inventory")
DIRECTIONS = tuple(permutations(("pandas", "polars", "duckdb"), 2))
NEGATIVES = ("missing_expected", "truncated_output", "wrong_binding")


def read(path):
    return json.loads(path.read_bytes())


def technical(matrix, integrity, cent):
    cells = matrix["matrix"]
    keys = {(row["case"], (row["source"], row["target"]), row["fault"]) for row in cells}
    expected = set(product(DOMAINS, DIRECTIONS, (False, True)))
    correct = [row for row in cells if not row["fault"]]
    faulty = [row for row in cells if row["fault"]]
    approved = sum(row.get("status") == 0 and row.get("publishable") is True for row in correct)
    blocked = sum(row.get("status") == 1 and row.get("publishable") is False for row in faulty)
    negative_keys = {(row["domain"], row["case"]) for row in integrity}
    loads = matrix["publication"]
    times = [row["elapsed_seconds"] for row in cells]
    return {
        "runtime": matrix["runtime"],
        "requested_rows_per_domain": matrix.get("requested_rows_per_domain"),
        "correct_approved": approved,
        "faulty_blocked": blocked,
        "wrongly_approved": sum(row.get("publishable") is True for row in faulty),
        "incomplete_approved": sum(row["accepted"] for row in integrity)
        + sum(row.get("missing_r", {}).get("publishable") is True for row in loads),
        "evidence_rejections": sum(row["structured_rejection"] for row in integrity),
        "idempotent_reloads": sum(row.get("idempotent_reload") is True for row in loads),
        "exact_rollbacks": sum(row.get("rollback_exact") is True for row in loads),
        "cent_transfer_blocked": cent["passed"] and cent["same_total"],
        "seconds_median": statistics.median(times),
        "seconds_max": max(times),
        "technical_pass": (
            keys == expected
            and len(cells) == len(expected)
            and approved == blocked == 18
            and all(row["passed"] for row in cells)
            and negative_keys == set(product(DOMAINS, NEGATIVES))
            and len(integrity) == 9
            and all(row["structured_rejection"] for row in integrity)
            and {row["case"] for row in loads} == set(DOMAINS)
            and len(loads) == 3
            and all(row["passed"] for row in loads)
            and cent["passed"]
            and cent["same_total"]
            and cent["changed_rows"] == 2
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for title in (
        "windows",
        "arm64",
        "integrity-windows",
        "integrity-arm64",
        "cent-windows",
        "cent-arm64",
        "detector",
        "output",
    ):
        parser.add_argument(f"--{title}", required=True, type=Path)
    args = parser.parse_args()
    windows, arm64, detector = read(args.windows), read(args.arm64), read(args.detector)
    fixed = windows["fixtures_manifest_sha256"]
    if fixed != arm64["fixtures_manifest_sha256"] or fixed != detector["manifest_sha256"]:
        raise ValueError(
            "The platform and model receipts must refer to the same fixed fixture manifest"
        )
    tech = {
        "windows": technical(windows, read(args.integrity_windows), read(args.cent_windows)),
        "arm64": technical(arm64, read(args.integrity_arm64), read(args.cent_arm64)),
    }
    models = {}
    for domain in DOMAINS:
        stats = detector["domains"][domain]["real_data_candidate"]["paired"]
        models[domain] = {
            "sensitivity": stats["sensitivity"],
            "false_alarm_rate": stats["false_alarm_rate"],
            "coverage": stats["coverage"],
            "model_target_met": (
                stats["sensitivity"] >= 0.95
                and stats["false_alarm_rate"] <= 0.05
                and stats["coverage"] == 1
            ),
        }
    result = {
        "fixed_fixture_sha256": fixed,
        "technical": tech,
        "model": models,
        "technical_criteria_met": all(item["technical_pass"] for item in tech.values()),
        "replacement_model_criteria_met": all(item["model_target_met"] for item in models.values()),
        "release_artifact_verified_here": False,
    }
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["technical_criteria_met"] else 1)


if __name__ == "__main__":
    main()
