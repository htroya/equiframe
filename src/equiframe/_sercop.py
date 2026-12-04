"""Use the frozen SERCOP detector with verified captures and base R."""

from __future__ import annotations

import math
import shutil
from importlib.resources import as_file, files
from pathlib import Path
from typing import Literal

from equiframe._base import FrozenModel, NonNegativeInt, Text
from equiframe._bundled_r import bundled_r
from equiframe.comparison_types import ComparisonResult
from equiframe.contracts import Contract
from equiframe.detector_types import DetectorBundle
from equiframe.detectors import detect_component, read_detector_bundle
from equiframe.errors import CapabilityError, EquiFrameError
from equiframe.evidence import publish_json
from equiframe.execution_types import ExecutionResult
from equiframe.profile_types import ProfileVector
from equiframe.profiles import _profile_bound_reference, _profile_execution
from equiframe.r_review import RReviewOptions, _review_with_r
from equiframe.serialization import contract_fingerprint
from equiframe.types import Sha256
from equiframe.verify import verification_summary
from equiframe.verify_types import VerificationResult

_GROUPED_NULLABLE_REFERENCE = ("source", "amount")
_SCORE_RESOLUTION = 1e-12


class SercopModelInfo(FrozenModel):
    schema_version: Literal["1.0"]
    model_id: Text
    model_sha256: Sha256
    contract: Contract
    contract_sha256: Sha256
    training_wheel_sha256: Sha256
    source: Text
    license: Text
    source_years: tuple[int, ...]
    training_lots: NonNegativeInt
    calibration_lots: NonNegativeInt
    evaluation_lots: NonNegativeInt


def bundled_model() -> tuple[SercopModelInfo, DetectorBundle]:
    scope = files("equiframe").joinpath("_sercop_assets")
    info = SercopModelInfo.model_validate_json(scope.joinpath("manifest.json").read_bytes())
    if contract_fingerprint(info.contract) != info.contract_sha256:
        raise ValueError("bundled SERCOP contract fingerprint mismatch")
    with as_file(scope.joinpath("detector.json")) as local:
        bundle = read_detector_bundle(local, expected_sha256=info.model_sha256)
    if bundle.m.state != "ready":
        raise ValueError("bundled SERCOP Isolation Forest is not calibrated")
    return info, bundle


def score_profile(bundle: DetectorBundle, profile: ProfileVector) -> dict[str, object]:
    detection = detect_component(bundle, (profile,), method="isolation_forest")
    item = detection.decisions[0]
    return {
        "state": item.result.decision,
        "score": item.score,
        "threshold": bundle.m.threshold,
        "model_sha256": detection.bundle_sha256,
        "reason": item.result.reason,
    }


def unavailable(reason: str) -> dict[str, object]:
    return {"state": "not_evaluable", "reason": reason}


def compare_profile_scores(
    candidate: dict[str, object], reference: dict[str, object], reference_sha256: str
) -> dict[str, object]:
    """Compare scores from the same frozen forest and retain the absolute decisions."""
    observed, expected = candidate.get("score"), reference.get("score")
    model_sha256 = candidate.get("model_sha256")
    if not (
        isinstance(observed, float)
        and isinstance(expected, float)
        and math.isfinite(observed)
        and math.isfinite(expected)
        and isinstance(model_sha256, str)
        and model_sha256 == reference.get("model_sha256")
        and candidate.get("state") in ("alert", "no_alert")
        and reference.get("state") in ("alert", "no_alert")
    ):
        return unavailable("paired_forest_scores_unavailable")
    delta = observed - expected
    return {
        "state": "alert" if abs(delta) > _SCORE_RESOLUTION else "no_alert",
        "candidate_score": observed,
        "reference_score": expected,
        "score_delta": delta,
        "score_resolution": _SCORE_RESOLUTION,
        "reference_sha256": reference_sha256,
        "model_sha256": model_sha256,
    }


def _reference_conditioned_forest(
    bundle: DetectorBundle | None,
    candidate: dict[str, object],
    execution: ExecutionResult,
    comparison: ComparisonResult,
) -> dict[str, object]:
    if not (
        comparison.complete
        and comparison.counts.final
        and comparison.state in ("equivalent", "different")
        and comparison.right is not None
    ):
        return unavailable("bound_expected_comparison_unavailable")
    if bundle is None or not isinstance(candidate.get("score"), float):
        return unavailable("paired_forest_scores_unavailable")
    reference = comparison.right.data
    try:
        vector = _profile_bound_reference(
            execution,
            reference,
            spec=bundle.fit.preprocessor.spec,
            grouped_nullable_reference=_GROUPED_NULLABLE_REFERENCE,
        )
        if any(observation.state == "not_evaluable" for observation in vector.observations):
            return unavailable("reference_profile_incomplete")
        return compare_profile_scores(candidate, score_profile(bundle, vector), reference.sha256)
    except (OSError, ValueError, EquiFrameError):
        return unavailable("reference_profile_or_detection_failed")


def _case(exact_state: str, forest_state: object, r_state: object) -> tuple[str, bool]:
    """Name the evidence for the ETL decision and whether it needs review."""
    if exact_state not in {"equivalent", "different"}:
        return "exact_comparison_unavailable", True
    if r_state in ("equivalent", "different") and r_state != exact_state:
        return "comparators_disagree", True
    if forest_state not in ("alert", "no_alert"):
        return "isolation_forest_unavailable", True
    if r_state != exact_state:
        return "r_confirmation_unavailable", True
    if exact_state == "equivalent" and forest_state == "no_alert":
        return "equivalent", False
    if exact_state == "different" and forest_state == "alert":
        return "difference_detected", False
    if exact_state == "equivalent":
        return "false_alarm_confirmed", False
    return "miss_confirmed", False


def _review_capture_with_r(comparison: ComparisonResult, rscript: str) -> dict[str, object]:
    assert comparison.left is not None and comparison.right is not None
    runtime = None
    origin = "explicit"
    if rscript == "auto":
        try:
            runtime = bundled_r()
        except CapabilityError as error:
            if str(error) != "rscript_bundled_platform_unavailable":
                raise
            system_rscript = shutil.which("Rscript")
            if system_rscript is None:
                raise
            rscript = system_rscript
            origin = "system"
        else:
            rscript = str(runtime.executable)
            origin = "bundled"
    review = _review_with_r(
        comparison.left.data,
        comparison.right.data,
        contract=comparison.spec,
        comparison=comparison,
        options=RReviewOptions(rscript=rscript),
        runtime=runtime,
    )
    report = {**review.model_dump(mode="json"), "python_state": comparison.state, "runtime": origin}
    if runtime is not None:
        report["runtime_manifest_sha256"] = runtime.manifest_sha256
    return report


def assess_capture(
    result: VerificationResult, output: Path, rscript: str
) -> tuple[int, dict[str, object]]:
    """Report the unchanged contract verdict and independently observed IF/R results."""
    report: dict[str, object] = {"contract": verification_summary(result)}
    scope = output / (result.verification_id + "-sercop")
    scope.mkdir(exist_ok=False)
    names = tuple(item.output for item in result.expected if item.output is not None)
    scored: dict[str, dict[str, object]] = {}
    conditioned: dict[str, dict[str, object]] = {}
    reviewed: dict[str, dict[str, object]] = {}
    cases: dict[str, dict[str, object]] = {}
    model: SercopModelInfo | None
    bundle: DetectorBundle | None
    try:
        model, bundle = bundled_model()
    except (OSError, ValueError, EquiFrameError):
        model = bundle = None
    if model is not None:
        report["model"] = model.model_dump(mode="json")

    if result.integrity.state != "passed":
        reason = "capture_integrity_unavailable"
    elif model is not None and contract_fingerprint(result.contract) != model.contract_sha256:
        reason = "contract_outside_sercop_scope"
    else:
        reason = None

    comparisons = {item.comparison_id: item for item in result.comparisons}
    expected_checks = {item.output: item for item in result.expected}
    captures = dict(result.executions)
    for name in names:
        conditioned[name] = unavailable("bound_expected_comparison_unavailable")
        execution = captures.get(name)
        if reason is not None or execution is None or execution.output is None:
            problem = reason or "execution_receipt_unavailable"
            scored[name] = unavailable(problem)
            conditioned[name] = unavailable(problem)
            reviewed[name] = unavailable(problem)
            cases[name] = {"state": problem, "review_required": True}
            continue
        if bundle is None:
            scored[name] = unavailable("bundled_model_unavailable")
        else:
            try:
                profile = _profile_execution(
                    execution,
                    spec=bundle.fit.preprocessor.spec,
                    work_dir=scope,
                    grouped_nullable_reference=_GROUPED_NULLABLE_REFERENCE,
                )
                scored[name] = (
                    score_profile(bundle, profile.vector)
                    if profile.complete
                    else unavailable("profile_incomplete")
                )
                scored[name]["profile_policy"] = "sercop-grouped-reference-present-amounts-1"
                if not profile.complete:
                    scored[name]["unavailable_features"] = [
                        {"name": observation.name, "reason": observation.reason}
                        for observation in profile.vector.observations
                        if observation.state == "not_evaluable"
                    ]
            except (OSError, ValueError, EquiFrameError):
                scored[name] = unavailable("profile_or_detection_failed")

        check = expected_checks[name]
        comparison = comparisons.get(check.comparison_id or "")
        if (
            comparison is None
            or comparison.left is None
            or comparison.right is None
            or comparison.left.data.sha256 != execution.output.data.sha256
            or comparison.right.data.sha256 != result.binding.expected_sha256
        ):
            reviewed[name] = unavailable("bound_expected_comparison_unavailable")
            cases[name] = {
                "state": "bound_expected_comparison_unavailable",
                "review_required": True,
            }
            continue
        exact_state = comparison.state if comparison.complete else "not_evaluable"
        forest_state = scored[name]["state"]
        conditioned[name] = _reference_conditioned_forest(
            bundle, scored[name], execution, comparison
        )
        try:
            review = _review_capture_with_r(comparison, rscript)
        except CapabilityError as error:
            review = unavailable(str(error))
        except (OSError, ValueError, EquiFrameError):
            review = unavailable("r_review_failed")
        reviewed[name] = review
        r_state = review["state"] if review.get("complete") is True else "not_evaluable"
        case, needs_review = _case(exact_state, forest_state, r_state)
        cases[name] = {"state": case, "review_required": needs_review}
        if conditioned[name]["state"] in ("alert", "no_alert"):
            contextual_case, _ = _case(exact_state, conditioned[name]["state"], r_state)
            cases[name]["reference_conditioned_case"] = contextual_case

    # Verification orders input and output self-comparisons by their captured artifacts.
    input_failures = {
        name: item
        for (name, _), item in zip(result.input_artifacts, result.input_comparisons, strict=True)
        if item.state == "different"
    }
    output_failures = {
        name: item
        for (name, _), item in zip(
            result.outputs, result.comparisons[: len(result.outputs)], strict=True
        )
        if item.state == "different"
    }
    for name, case_report in cases.items():
        if input_failures or name in output_failures:
            case_report["comparison_case"] = case_report["state"]
            case_report["state"] = "contract_constraints_failed"

    review_required = len(cases) != result.coverage.outputs_requested or any(
        case["review_required"] is True for case in cases.values()
    )
    ready = bool(names) and not review_required
    code = result.exit_code or (0 if ready else 3)
    report.update(
        isolation_forest=scored,
        reference_conditioned_isolation_forest=conditioned,
        r_review=reviewed,
        cases=cases,
        constraint_failures=[
            {
                "scope": scope_name,
                "name": name,
                "comparison_id": item.comparison_id,
                "contract_violations": item.counts.contract_violations,
            }
            for scope_name, failures in (("input", input_failures), ("output", output_failures))
            for name, item in failures.items()
        ],
        review_required=review_required or code == 3,
        coverage_reason=reason,
        publishable=code == 0,
        exit_code=code,
    )
    publish_json(report, scope / "report.json")
    return code, report
