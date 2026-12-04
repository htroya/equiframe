"""Assess declared ETL outputs using a frozen volume forest and base R."""

from __future__ import annotations

import math
import shutil
from importlib.resources import as_file, files
from pathlib import Path

from equiframe._bundled_r import bundled_r
from equiframe._sercop import compare_profile_scores, score_profile, unavailable
from equiframe.detectors import read_detector_bundle
from equiframe.errors import EquiFrameError
from equiframe.evidence import publish_json
from equiframe.profile_types import (
    FeatureObservation,
    ProfileFeature,
    ProfileSpec,
    ProfileVector,
    profile_spec_fingerprint,
)
from equiframe.r_review import RReviewOptions, _review_with_r
from equiframe.verify import verification_summary
from equiframe.verify_types import VerificationResult

MODEL_ID = "batch-volume-synthetic-2"
VOLUME_SPEC = ProfileSpec(
    family="aggregations",
    features=(
        ProfileFeature(name="output_rows", table="output", metric="log_filas"),
        ProfileFeature(
            name="output_input_ratio",
            table="output",
            metric="razon_salida_entrada",
            denominator_table="inputs",
        ),
    ),
)


def volume_profile(output_rows: int, input_rows: int | None) -> ProfileVector:
    count = FeatureObservation(
        name="output_rows", state="available", numerator=output_rows, value=math.log1p(output_rows)
    )
    if input_rows is None:
        ratio = FeatureObservation(
            name="output_input_ratio", state="not_applicable", reason="no_input_snapshot"
        )
    elif input_rows == 0:
        ratio = FeatureObservation(
            name="output_input_ratio",
            state="undefined",
            numerator=output_rows,
            denominator=0,
            reason="empty_denominator",
        )
    else:
        ratio = FeatureObservation(
            name="output_input_ratio",
            state="available",
            numerator=output_rows,
            denominator=input_rows,
            value=output_rows / input_rows,
        )
    return ProfileVector(
        spec=VOLUME_SPEC,
        spec_sha256=profile_spec_fingerprint(VOLUME_SPEC),
        observations=(count, ratio),
    )


def assess_batch(
    result: VerificationResult, output: Path, rscript: str
) -> tuple[int, dict[str, object]]:
    """Apply all three components to each bound candidate before allowing publication."""
    assets = files("equiframe").joinpath("_batch_assets")
    try:
        digest = assets.joinpath("detector.sha256").read_text(encoding="ascii").strip()
        with as_file(assets.joinpath("detector.json")) as path:
            bundle = read_detector_bundle(path, expected_sha256=digest)
    except (OSError, ValueError, EquiFrameError):
        bundle = None

    runtime = None
    runtime_origin = "explicit"
    if rscript == "auto":
        try:
            runtime = bundled_r()
            rscript = str(runtime.executable)
            runtime_origin = "bundled"
        except (OSError, ValueError, EquiFrameError):
            rscript = shutil.which("Rscript") or ""
            runtime_origin = "system"

    checks = {item.output: item for item in result.expected}
    comparisons = {item.comparison_id: item for item in result.comparisons}
    output_counts = dict(
        zip(
            (name for name, _ in result.outputs),
            result.comparisons[: len(result.outputs)],
            strict=True,
        )
    )
    input_rows = None
    if (
        result.input_artifacts
        and len(result.input_artifacts) == len(result.input_comparisons)
        and all(item.counts.final for item in result.input_comparisons)
    ):
        input_rows = sum(item.counts.left_rows for item in result.input_comparisons)

    cases: dict[str, dict[str, object]] = {}
    for name, artifact in result.outputs:
        forest = unavailable("bound_output_unavailable")
        conditioned = unavailable("bound_reference_unavailable")
        review = unavailable("bound_reference_unavailable")
        exact_state = "not_evaluable"
        own_output = output_counts[name]
        if (
            result.integrity.state == "passed"
            and own_output.left is not None
            and own_output.left.data.sha256 == artifact.sha256
            and own_output.counts.final
        ):
            if bundle is None:
                forest = unavailable("bundled_volume_model_unavailable")
            else:
                try:
                    profile = volume_profile(own_output.counts.left_rows, input_rows)
                    forest = score_profile(bundle, profile)
                    forest["profile"] = profile.model_dump(mode="json")
                except (OSError, ValueError, EquiFrameError):
                    forest = unavailable("volume_scoring_failed")
        check = checks.get(name)
        comparison = comparisons.get(check.comparison_id or "") if check is not None else None
        if (
            result.integrity.state == "passed"
            and comparison is not None
            and comparison.left is not None
            and comparison.right is not None
            and comparison.left.data.sha256 == artifact.sha256
            and comparison.right.data.sha256 == result.binding.expected_sha256
        ):
            if comparison.complete:
                exact_state = comparison.state
            if (
                exact_state in ("equivalent", "different")
                and comparison.counts.final
                and bundle is not None
            ):
                try:
                    reference = volume_profile(comparison.counts.right_rows, input_rows)
                    conditioned = compare_profile_scores(
                        forest, score_profile(bundle, reference), comparison.right.data.sha256
                    )
                except (OSError, ValueError, EquiFrameError):
                    conditioned = unavailable("reference_volume_scoring_failed")
            if not rscript:
                review = unavailable("rscript_unavailable")
            else:
                try:
                    r_result = _review_with_r(
                        comparison.left.data,
                        comparison.right.data,
                        contract=comparison.spec,
                        comparison=comparison,
                        options=RReviewOptions(rscript=rscript),
                        runtime=runtime,
                    )
                    review = {**r_result.model_dump(mode="json"), "runtime": runtime_origin}
                    if runtime is not None:
                        review["runtime_manifest_sha256"] = runtime.manifest_sha256
                except (OSError, ValueError, EquiFrameError):
                    review = unavailable("r_review_failed")

        complete = (
            forest["state"] in ("alert", "no_alert")
            and review.get("complete") is True
            and review["state"] == exact_state
            and exact_state in ("equivalent", "different")
        )
        cases[name] = {
            "isolation_forest": forest,
            "reference_conditioned_isolation_forest": conditioned,
            "r_review": review,
            "exact_state": exact_state,
            "complete": complete,
        }

    complete = len(cases) == result.coverage.outputs_requested and all(
        item["complete"] is True for item in cases.values()
    )
    code = result.exit_code or (0 if complete else 3)
    report = {
        "schema_version": "1.0",
        "model_id": MODEL_ID,
        "model_scope": "synthetically calibrated output volume and input/output ratio",
        "contract": verification_summary(result),
        "cases": cases,
        "complete": complete,
        "publishable": code == 0,
        "exit_code": code,
    }
    scope = output / (result.verification_id + "-assessment")
    scope.mkdir(exist_ok=False)
    publish_json(report, scope / "report.json")
    return code, report
