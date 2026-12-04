"""Run the public acceptance CLI on real-data migrations and check transactional loading."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from itertools import permutations
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from acceptance_cases import POLICY, inventory, procurement, sales
from prepare_inputs import sha256

import equiframe as ef
from equiframe.evidence import describe_file, publish_json
from equiframe.verify import _execution_plan_sha256

DIRECTIONS = tuple(permutations(("pandas", "polars", "duckdb"), 2))


def write_reference(table, path):
    with path.open("xb") as stream, pa.ipc.new_file(stream, table.schema) as writer:
        writer.write_table(table)
    identity = describe_file(path, path.parent)
    return ef.ArtifactRef(
        schema_version="1.0",
        uri=path.as_uri(),
        format="arrow",
        media_type="application/vnd.apache.arrow.file",
        sha256=identity.sha256,
        size_bytes=identity.size_bytes,
    )


def bind(execution, reference, root):
    if execution.output is None:
        raise ValueError("A completed native output is required to build an acceptance request")
    contract = execution.plan.contract
    plan = _execution_plan_sha256(execution)
    bindings = tuple((item.name, item.data.sha256) for item in execution.inputs)
    publish_json(
        ef.ReferenceBinding(
            contract_sha256=ef.contract_fingerprint(contract),
            plan_sha256=plan,
            comparison_spec_sha256=ef.comparison_fingerprint(
                ef.ComparisonSpec(contract=contract, policy=POLICY)
            ),
            snapshots=bindings,
            outputs=(),
            expected_sha256=reference.sha256,
        ),
        root / "binding.json",
    )
    publish_json(
        ef.VerificationRequest(
            contract=contract,
            policy=POLICY,
            plan_sha256=plan,
            snapshots=tuple(
                ef.PipelineInput(name=item.name, artifact=item.data) for item in execution.inputs
            ),
            expected=reference,
            outputs=(ef.PipelineInput(name="candidate", artifact=execution.output.data),),
            executions=(("candidate", execution),),
        ),
        root / "request.json",
    )


def assess(root, rscript, review_name="review"):
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "equiframe",
            "verify",
            "assess",
            str(root / "request.json"),
            "--require-execution",
            "--reference-binding",
            str(root / "binding.json"),
            "--output",
            str(root / review_name),
            "--rscript",
            rscript,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
        check=False,
    )
    if not process.stdout:
        raise RuntimeError(process.stderr.strip() or "The acceptance CLI did not emit a report")
    return process.returncode, json.loads(process.stdout)


def run_job(case, source, target, root, rscript, fault):
    record = {"case": case.name, "source": source, "target": target, "fault": fault}
    started = time.perf_counter()
    try:
        root.mkdir(parents=True, exist_ok=False)
        reference = write_reference(case.expected, root / "expected.arrow")
        run = ef.migrate(
            ef.MigrationSpec(
                contract=case.contract,
                ir=case.faulty_ir if fault else case.ir,
                source_engine=source,
                target_engine=target,
                comparison_policy=POLICY,
            ),
            source=ef.LocalDataSource(
                {name: ef.ArrowInput(table) for name, table in case.inputs.items()}
            ),
            expected=ef.ArrowInput(case.expected),
            work_dir=root / "migration",
        )
        record["migration_exit"] = run.exit_code
        if run.source is None or run.target is None:
            raise ValueError("Migration did not execute both native backends")
        execution = run.target.execution
        if execution.state != "completed" or execution.output is None:
            raise ValueError(f"{target} execution {execution.state}: {execution.problem}")
        if run.source.execution.plan.engine != source or execution.plan.engine != target:
            raise ValueError("Native engines differ from the requested migration")
        bind(execution, reference, root)
        code, proof = assess(root, rscript)
        summary = proof["cases"]["candidate"]
        exact = summary["exact_state"]
        r_state = summary["r_review"]["state"]
        expected_state = "different" if fault else "equivalent"
        record.update(
            exact=exact,
            r=r_state,
            status=code,
            publishable=proof["publishable"],
            receipt=str(root / "request.json"),
            output_sha256=execution.output.data.sha256,
            reference_sha256=reference.sha256,
            output_rows=execution.output.row_count,
            r_runtime=summary["r_review"].get("r_version"),
            absolute_forest=summary["isolation_forest"]["state"],
            paired_forest=summary["reference_conditioned_isolation_forest"]["state"],
        )
        record["passed"] = (
            exact == r_state == expected_state
            and code == int(fault)
            and proof["publishable"] is (not fault)
            and run.exit_code == int(fault)
        )
    except (
        OSError,
        ValueError,
        RuntimeError,
        ef.EquiFrameError,
        subprocess.SubprocessError,
    ) as error:
        record.update(passed=False, error=type(error).__name__, detail=str(error))
    record["elapsed_seconds"] = round(time.perf_counter() - started, 3)
    print(json.dumps(record), flush=True)
    return record


def destination_load(record, path):
    """The evaluated loader consumes a verified capture and never stages a rejected batch."""
    if not (
        record["passed"]
        and record.get("publishable")
        and record.get("exact") == record.get("r") == "equivalent"
    ):
        return False
    request = ef.VerificationRequest.model_validate_json(Path(record["receipt"]).read_bytes())
    (candidate,) = request.outputs
    if candidate.artifact.sha256 != record["output_sha256"]:
        raise ValueError("Verified identity differs from the output selected for loading")
    table = ef.read_table(candidate.artifact)
    with duckdb.connect(str(path)) as destination:
        destination.register("incoming", table)
        destination.execute("BEGIN")
        try:
            destination.execute("CREATE OR REPLACE TABLE accepted AS SELECT * FROM incoming")
            destination.execute("COMMIT")
        except BaseException:
            destination.execute("ROLLBACK")
            raise
    return True


def snapshot(path, key):
    with (
        duckdb.connect(str(path), read_only=True) as destination,
        destination.table("accepted").arrow() as reader,
    ):
        table = reader.read_all()
    return table.sort_by([(column, "ascending") for column in key])


def interrupt_write(path, marker):
    command = """import pathlib, sys, time, duckdb
connection = duckdb.connect(sys.argv[1])
connection.execute('BEGIN')
connection.execute('DELETE FROM accepted')
assert connection.execute('SELECT COUNT(*) FROM accepted').fetchone() == (0,)
pathlib.Path(sys.argv[2]).write_text('transaction open', encoding='utf-8')
time.sleep(120)
"""
    child = subprocess.Popen([sys.executable, "-c", command, str(path), str(marker)])
    try:
        end = time.monotonic() + 35
        while not marker.exists() and child.poll() is None and time.monotonic() < end:
            time.sleep(0.1)
        if not marker.exists() or child.poll() is not None:
            raise RuntimeError("The child did not reach the uncommitted write checkpoint")
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)


def run_publication(case, matrix, root):
    result = {"case": case.name}
    good = next((item for item in matrix if item["passed"] and item.get("publishable")), None)
    if good is None:
        return {**result, "passed": False, "reason": "no_verified_load_candidate"}
    root.mkdir(parents=True)
    path = root / "destination.duckdb"
    key = case.contract.output.schema_spec.keys[0].columns
    if not destination_load(good, path):
        raise AssertionError("A verified load must commit")
    original = snapshot(path, key)
    incomplete_root = Path(good["receipt"]).parent
    code, incomplete = assess(incomplete_root, str(root / "missing-rscript"), "missing-review")
    incomplete_case = incomplete["cases"]["candidate"]
    result["missing_r"] = {
        "code": code,
        "publishable": incomplete["publishable"],
        "state": incomplete_case["r_review"]["state"],
    }
    result["incomplete_load_rejected"] = not destination_load(
        {
            **good,
            "publishable": incomplete["publishable"],
            "r": incomplete_case["r_review"]["state"],
        },
        path,
    )
    result["divergent_loads_rejected"] = all(
        not destination_load(item, path) for item in matrix if item["fault"]
    )
    rejected_unchanged = original.equals(snapshot(path, key))
    interrupt_write(path, root / "transaction-open")
    result["rollback_exact"] = original.equals(snapshot(path, key))
    reloaded = destination_load(good, path)
    result["idempotent_reload"] = reloaded and original.equals(snapshot(path, key))
    result["published_rows"] = original.num_rows
    result["passed"] = (
        code == 3
        and incomplete["publishable"] is False
        and result["incomplete_load_rejected"]
        and result["divergent_loads_rejected"]
        and rejected_unchanged
        and result["rollback_exact"]
        and result["idempotent_reload"]
    )
    print(json.dumps(result), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--rscript", default="auto")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument(
        "--rows", type=int, help="Run the full matrix on the first N reserved rows per domain."
    )
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.rows is not None and args.rows < 1:
        parser.error("--rows must be positive")
    fixtures = args.fixtures.resolve(strict=True)
    manifest = json.loads((fixtures / "manifest.json").read_bytes())

    def data(domain, part="holdout"):
        path = fixtures / f"{domain}_{part}.parquet"
        if sha256(path) != manifest["fixtures"][domain][part]["sha256"]:
            raise ValueError(f"Fixture integrity failure for {domain}/{part}")
        table = pq.read_table(path)
        limit = 768 if args.smoke else args.rows
        return table.slice(0, limit) if limit is not None else table

    cases = (
        procurement(data("procurement")),
        sales(data("sales")),
        inventory(data("inventory"), data("inventory", "train")),
    )
    destination = args.output.absolute()
    destination.mkdir(exist_ok=False)
    jobs = [
        (
            case,
            source,
            target,
            destination / case.name / f"{source}-{target}-{'fault' if fault else 'correct'}",
            args.rscript,
            fault,
        )
        for case in cases
        for source, target in (DIRECTIONS[:1] if args.smoke else DIRECTIONS)
        for fault in (False, True)
    ]
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        matrix = list(executor.map(lambda job: run_job(*job), jobs))
    publication = []
    for case in cases:
        records = [item for item in matrix if item["case"] == case.name]
        try:
            publication.append(run_publication(case, records, destination / f"publish-{case.name}"))
        except (OSError, ValueError, RuntimeError, AssertionError, duckdb.Error) as error:
            publication.append(
                {
                    "case": case.name,
                    "passed": False,
                    "error": type(error).__name__,
                    "detail": str(error),
                }
            )
    report = {
        "runtime": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "packages": {
                name: version(name)
                for name in ("equiframe", "pandas", "polars", "duckdb", "pyarrow")
            },
        },
        "fixtures_manifest_sha256": sha256(fixtures / "manifest.json"),
        "smoke": args.smoke,
        "requested_rows_per_domain": 768 if args.smoke else args.rows,
        "matrix": matrix,
        "publication": publication,
    }
    publish_json(report, destination / "summary.json")
    raise SystemExit(0 if all(item["passed"] for item in (*matrix, *publication)) else 1)


if __name__ == "__main__":
    main()
