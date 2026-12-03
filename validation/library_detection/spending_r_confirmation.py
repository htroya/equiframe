"""Check the exact comparison and bundled R on a separate SERCOP CSV export."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import tempfile
from collections import Counter
from pathlib import Path

from public_spending import ENGINES, FILES, cohort, execute_case, select_cases


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv-dir", required=True, type=Path)
    for filename in FILES:
        parser.add_argument(f"--{Path(filename).stem}-sha256", required=True)
    args = parser.parse_args()
    version = importlib.metadata.version("equiframe")
    if version != "0.16.1":
        raise ValueError("This verification uses the released EquiFrame 0.16.1 wheel")
    source_hashes = {name: vars(args)[f"{Path(name).stem}_sha256"] for name in FILES}
    procedures, cohort_stats = cohort(args.csv_dir, expected_hashes=source_hashes)
    cases, selections = select_cases(
        procedures, dict(training=0, development=0, calibration=0, test=48, normal=24, shift=0)
    )
    records = []
    missing = []
    per_engine: dict[str, Counter[str]] = {name: Counter() for name in ENGINES}
    with tempfile.TemporaryDirectory(prefix="equiframe-spending-r-") as tmp:
        for case in cases:
            for engine in ENGINES:
                with tempfile.TemporaryDirectory(dir=tmp) as observation:
                    record, _ = execute_case(
                        case, engine, Path(observation), profile=False, confirm_in_r=True
                    )
                records.append(record)
                review = record["r_review"]
                if not review["complete"] or review["state"] != record["comparison_state"]:
                    missing.append((case["index"], engine, review["state"], review["reason"]))
                else:
                    per_engine[engine]["tp" if record["divergent"] else "tn"] += 1
    passed = not missing and all(counts == {"tp": 24, "tn": 24} for counts in per_engine.values())
    print(
        json.dumps(
            {
                "passed": passed,
                "version": version,
                "dependencies": {name: importlib.metadata.version(name) for name in ENGINES},
                "source_hashes": source_hashes,
                "cohort": cohort_stats,
                "selections": selections,
                "case_counts": Counter(case["kind"] for case in cases),
                "per_engine": per_engine,
                "r_versions": sorted({row["r_review"]["r_version"] or "" for row in records}),
                "incomplete_or_disagreeing": missing,
                "records": records,
            },
            indent=2,
        )
    )
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
