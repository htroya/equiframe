"""Try incomplete and corrupt evidence on copies of successfully validated ETL requests."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import equiframe as ef
from equiframe.local import local_path


def run_case(receipt, output, name, rscript):
    output.mkdir(parents=True, exist_ok=False)
    request = json.loads((receipt / "request.json").read_bytes())
    binding = json.loads((receipt / "binding.json").read_bytes())
    if name == "missing_expected":
        request["expected"]["uri"] = (output / "unavailable-reference.arrow").as_uri()
    elif name == "truncated_output":
        (candidate,) = request["outputs"]
        artifact = ef.ArtifactRef.model_validate(candidate["artifact"])
        damaged = output / "truncated.arrow"
        with local_path(artifact).open("rb") as original, damaged.open("xb") as stream:
            shutil.copyfileobj(original, stream)
            stream.truncate(stream.tell() - 1)
        candidate["artifact"]["uri"] = damaged.as_uri()
        request["executions"][0][1]["output"]["data"]["uri"] = damaged.as_uri()
    elif name == "wrong_binding":
        binding["expected_sha256"] = "0" * 64
    request_path = output / "request.json"
    binding_path = output / "binding.json"
    request_path.write_text(json.dumps(request), encoding="utf-8")
    binding_path.write_text(json.dumps(binding), encoding="utf-8")
    command = [
        sys.executable,
        "-m",
        "equiframe",
        "verify",
        "assess",
        str(request_path),
        "--require-execution",
        "--reference-binding",
        str(binding_path),
        "--output",
        str(output / "review"),
        "--rscript",
        rscript,
    ]
    run = subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8", timeout=120, check=False
    )
    if run.stderr:
        (output / "diagnostic.txt").write_text(run.stderr, encoding="utf-8")
    report = json.loads(run.stdout) if run.stdout.strip() else {}
    accepted = report.get("publishable") is True or run.returncode == 0
    integrity = report.get("contract", {}).get("dimensions", {}).get("integrity", {}).get("state")
    if name == "wrong_binding":
        failure_matches = run.returncode == 3 and "reference_binding_mismatch" in run.stderr
    elif name == "missing_expected":
        failure_matches = run.returncode == 3 and integrity == "not_evaluable"
    else:
        failure_matches = run.returncode == 1 and integrity == "failed"
    structured = not accepted and failure_matches
    return {
        "case": name,
        "exit_code": run.returncode,
        "accepted": accepted,
        "integrity": integrity,
        "structured_rejection": structured,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rscript", default="auto")
    args = parser.parse_args()
    output = args.output.absolute()
    output.mkdir(exist_ok=False)
    cases = []
    for domain in ("procurement", "sales", "inventory"):
        receipt = args.smoke_dir / domain / "pandas-polars-correct"
        for name in ("missing_expected", "truncated_output", "wrong_binding"):
            result = {
                "domain": domain,
                **run_case(receipt, output / domain / name, name, args.rscript),
            }
            cases.append(result)
            print(json.dumps(result), flush=True)
    (output / "integrity-summary.json").write_text(json.dumps(cases, indent=2), encoding="utf-8")
    raise SystemExit(0 if all(case["structured_rejection"] for case in cases) else 1)


if __name__ == "__main__":
    main()
