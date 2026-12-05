"""Record like-for-like transport, R review and date fidelity measurements."""

import argparse
import hashlib
import json
import platform
import statistics
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--import-root", type=Path, required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--rscript", default="auto")
    args = parser.parse_args()
    if args.repeats < 3:
        parser.error("Use at least three repetitions")
    sys.path.insert(0, str(args.import_root.resolve(strict=True)))

    import pyarrow as pa

    import equiframe as ef
    from equiframe._diff_capture import DiffCaptureOptions, capture_native
    from equiframe.r_review import RReviewOptions, _table_lines, review_with_r

    options = RReviewOptions(rscript=args.rscript)
    workloads = {
        "integers": pa.table({f"count_{k}": [i + k for i in range(6500)] for k in range(6)}),
        "money_and_text": pa.table(
            {
                "id": range(4800),
                "entity": [f"Compañía {i % 97}" for i in range(4800)],
                "currency": ["EUR" if i % 2 else "USD" for i in range(4800)],
                "amount": pa.array(
                    [None if i % 37 == 0 else Decimal(i % 211) / 100 for i in range(4800)],
                    type=pa.decimal128(16, 2),
                ),
                "valid": [i % 41 != 0 for i in range(4800)],
            }
        ),
        "calendar": pa.table(
            {
                "id": range(5600),
                "day": pa.array(
                    [None if i % 41 == 0 else (i % 91) - 40 for i in range(5600)], type=pa.date32()
                ),
                "created_at": pa.array(
                    [i * 1_123_817 for i in range(5600)], type=pa.timestamp("ns")
                ),
                "reading": pa.array([i / 10.0 for i in range(5600)], type=pa.float32()),
            }
        ),
    }

    def transport(loaded):
        digest = hashlib.sha256()
        for line in _table_lines(loaded):
            digest.update((line + "\n").encode("ascii"))
        return digest.hexdigest()

    def times(operation):
        samples = []
        result = None
        for _ in range(args.repeats):
            start = time.perf_counter()
            result = operation()
            samples.append(time.perf_counter() - start)
        return result, {"seconds": samples, "median_seconds": statistics.median(samples)}

    measured = {}
    date_cases = []
    with tempfile.TemporaryDirectory(prefix="equiframe-r-matrix-") as tmp:
        root = Path(tmp)
        for name, table in workloads.items():
            loaded = capture_native(table, DiffCaptureOptions())
            transport(loaded)
            digest, stream = times(lambda loaded=loaded: transport(loaded))
            comparison = ef.diff(table, table, work_dir=root / name)

            def operation(name=name, comparison=comparison):
                review = review_with_r(
                    comparison.left.data,
                    comparison.right.data,
                    contract=comparison.spec,
                    comparison=comparison,
                    options=options,
                )
                if not review.complete or review.state != "equivalent" or review.binding is None:
                    raise ValueError(f"{name}: {review.state}, {review.reason}")
                return review

            operation()
            review, latency = times(operation)
            measured[name] = {
                "rows": table.num_rows,
                "columns": table.num_columns,
                "transport_sha256": digest,
                "transport": stream,
                "end_to_end": latency,
                "r_version": review.r_version,
            }

        day = 86_400_000
        for left_bits in (32, 64):
            for right_bits in (32, 64):
                for change in (0, 1):
                    tables = []
                    for bits, shift in ((left_bits, 0), (right_bits, change)):
                        scale = 1 if bits == 32 else day
                        dtype = pa.date32() if bits == 32 else pa.date64()
                        dates = pa.array([-5 * scale, 0, (9 + shift) * scale, None], type=dtype)
                        tables.append(pa.table({"day": dates}))
                    comparison = ef.diff(
                        *tables, work_dir=root / f"date-{left_bits}-{right_bits}-{change}"
                    )
                    expectation = "different" if change else "equivalent"
                    if comparison.state != expectation:
                        raise ValueError(
                            f"Python verdict {comparison.state} differs from {expectation}"
                        )
                    review = review_with_r(
                        *tables,
                        contract=comparison.spec,
                        comparison=comparison,
                        options=options,
                    )
                    if review.complete and review.state != expectation:
                        raise ValueError(f"R verdict {review.state} differs from {expectation}")
                    date_cases.append(
                        dict(
                            left_bits=left_bits,
                            right_bits=right_bits,
                            shift=change,
                            expected=expectation,
                            observed=review.state,
                            complete=review.complete,
                            reason=review.reason,
                        )
                    )

    result = {
        "label": args.label,
        "installed_version": ef.__version__,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "pyarrow": pa.__version__,
        "repeats": args.repeats,
        "reviewer_sha256": hashlib.sha256(
            Path(ef.__file__).with_name("_r_review.R").read_bytes()
        ).hexdigest(),
        "python_review_sha256": hashlib.sha256(
            Path(ef.__file__).with_name("r_review.py").read_bytes()
        ).hexdigest(),
        "workloads": measured,
        "calendar_cases": date_cases,
    }
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(
        json.dumps(
            {
                "label": args.label,
                "transport_seconds": {
                    name: row["transport"]["median_seconds"] for name, row in measured.items()
                },
                "end_to_end_seconds": {
                    name: row["end_to_end"]["median_seconds"] for name, row in measured.items()
                },
                "correct_complete_dates": sum(row["complete"] for row in date_cases),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
