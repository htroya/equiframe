"""Exercise the hybrid acceptance command on native ETL receipts and literal references."""

import json

import pytest
from test_migration_semantic_directions import DIRECTIONS, semantic_case
from test_sercop_acceptance import write_arrow
from typer.testing import CliRunner

import equiframe as ef
from equiframe._bundled_r import _platform
from equiframe.cli import app
from equiframe.evidence import publish_json
from equiframe.values import IntegerValue
from equiframe.verify import _execution_plan_sha256


def changed_plan(family, plan, *, erase=False):
    if family == "nulls_types":
        filter_node = ef.Filter(
            node_id="filter_out_record",
            source=plan.output,
            predicate=ef.Compare(
                operation="eq" if erase else "ne",
                left=ef.Column(name="id"),
                right=ef.LiteralExpression(
                    logical_type=ef.IntegerType(bits=64, signed=True),
                    value=IntegerValue(value=-1 if erase else 1),
                ),
            ),
        )
        return ef.RelationalPlan(nodes=(*plan.nodes, filter_node), output=filter_node.node_id)
    last = plan.nodes[-1]
    update = {"null_keys": "equal"} if family == "joins" else {"empty_sum": "zero"}
    return ef.RelationalPlan(
        nodes=(*plan.nodes[:-1], last.model_copy(update=update)), output=plan.output
    )


@pytest.mark.parametrize("family", ("nulls_types", "joins", "aggregations"))
@pytest.mark.parametrize("source,target", DIRECTIONS)
@pytest.mark.parametrize("fault", (False, True), ids=("conforming", "divergent"))
def test_native_etl_approval_uses_pretrained_forest_and_r(tmp_path, family, source, target, fault):
    assess_native_etl(tmp_path, family, source, target, fault)


@pytest.mark.parametrize("source,target", DIRECTIONS[:3])
def test_hybrid_approval_blocks_an_empty_output_when_rows_are_expected(tmp_path, source, target):
    assess_native_etl(tmp_path, "nulls_types", source, target, True, erase=True)


def assess_native_etl(tmp_path, family, source, target, fault, *, erase=False):
    try:
        _platform()
    except ef.CapabilityError:
        pytest.skip("no bundled R distribution for this platform")

    contract, plan, inputs, expected = semantic_case(family)
    if fault:
        plan = changed_plan(family, plan, erase=erase)
    native = ef.migrate(
        ef.MigrationSpec(contract=contract, ir=plan, source_engine=source, target_engine=target),
        source=ef.LocalDataSource({name: ef.ArrowInput(table) for name, table in inputs.items()}),
        expected=ef.ArrowInput(expected),
        work_dir=tmp_path / "migration",
    )
    execution = native.target.execution
    assert execution.state == "completed" and execution.plan.engine == target
    policy = ef.ComparisonPolicy(
        index="ignore",
        justification="The literal reference specifies identity in contract columns.",
    )
    plan_sha256 = _execution_plan_sha256(execution)
    snapshots = tuple(
        ef.PipelineInput(name=item.name, artifact=item.data) for item in execution.inputs
    )
    reference = write_arrow(expected, tmp_path / "reference.arrow")
    binding_path = tmp_path / "binding.json"
    publish_json(
        ef.ReferenceBinding(
            contract_sha256=ef.contract_fingerprint(execution.plan.contract),
            plan_sha256=plan_sha256,
            comparison_spec_sha256=ef.comparison_fingerprint(
                ef.ComparisonSpec(contract=execution.plan.contract, policy=policy)
            ),
            snapshots=tuple((item.name, item.data.sha256) for item in execution.inputs),
            outputs=(),
            expected_sha256=reference.sha256,
        ),
        binding_path,
    )
    request = tmp_path / "request.json"
    publish_json(
        ef.VerificationRequest(
            contract=execution.plan.contract,
            policy=policy,
            plan_sha256=plan_sha256,
            snapshots=snapshots,
            expected=reference,
            outputs=(ef.PipelineInput(name="candidate", artifact=execution.output.data),),
            executions=(("candidate", execution),),
        ),
        request,
    )
    run = CliRunner().invoke(
        app,
        [
            "verify",
            "assess",
            str(request),
            "--require-execution",
            "--reference-binding",
            str(binding_path),
            "--output",
            str(tmp_path / "review"),
        ],
    )
    assert run.exit_code == int(fault), (run.output, run.exception)
    report = json.loads(run.stdout)
    case = report["cases"]["candidate"]
    expected_state = "different" if fault else "equivalent"
    assert report["publishable"] is not fault
    assert case["exact_state"] == expected_state
    assert case["isolation_forest"]["state"] in {"alert", "no_alert"}
    assert case["isolation_forest"]["score"] is not None
    assert case["r_review"]["complete"] and case["r_review"]["state"] == expected_state
    if erase:
        assert execution.output.row_count == 0
