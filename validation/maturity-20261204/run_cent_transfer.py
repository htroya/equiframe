"""Check a real retail value change that preserves both cardinality and the total."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from acceptance_cases import INT, sales
from run_acceptance import run_job

import equiframe as ef
from equiframe.evidence import publish_json
from equiframe.values import DecimalValue, IntegerValue


def altered_sales(case):
    countries = defaultdict(list)
    for row in case.expected.to_pylist():
        countries[row["country"]].append(row["row_id"])
    debit, credit = next(ids[:2] for ids in countries.values() if len(ids) > 1)
    operand = ef.DecimalType(precision=25, scale=4)
    result = ef.DecimalType(precision=26, scale=4)

    def test(key):
        return ef.Compare(
            operation="eq",
            left=ef.Column(name="row_id"),
            right=ef.LiteralExpression(
                logical_type=INT, value=IntegerValue(value=key), unit="units"
            ),
        )

    def amount(value):
        return ef.LiteralExpression(
            logical_type=operand, value=DecimalValue(value=value), unit="gbp"
        )

    delta = ef.Conditional(
        predicate=test(debit),
        then=amount("-0.01"),
        otherwise=ef.Conditional(
            predicate=test(credit), then=amount("0.01"), otherwise=amount("0")
        ),
    )
    change = ef.Project(
        node_id="balanced_shift",
        source=case.ir.output,
        columns=(
            *(
                ef.NamedExpression(name=column, expression=ef.Column(name=column))
                for column in case.expected.column_names
                if column != "net"
            ),
            ef.NamedExpression(
                name="net",
                expression=ef.Arithmetic(
                    operation="add",
                    left=ef.Column(name="net"),
                    right=delta,
                    logical_type=result,
                    unit="gbp",
                ),
            ),
        ),
    )
    cast = ef.Cast(
        node_id="guarded_precision",
        source=case.ir.output,
        columns=(ef.CastColumn(column="net", logical_type=result),),
    )
    outputs = case.contract.output.schema_spec
    columns = tuple(
        column.model_copy(update={"logical_type": result}) if column.name == "net" else column
        for column in outputs.columns
    )
    table_spec = case.contract.output.model_copy(
        update={"schema_spec": outputs.model_copy(update={"columns": columns})}
    )
    declared = case.contract.model_copy(update={"output": table_spec})
    expected = case.expected.set_column(
        case.expected.column_names.index("net"),
        "net",
        case.expected["net"].cast(pa.decimal128(26, 4)),
    )
    return replace(
        case,
        contract=declared,
        expected=expected,
        ir=ef.RelationalPlan(nodes=(*case.ir.nodes, cast), output="guarded_precision"),
        faulty_ir=ef.RelationalPlan(nodes=(*case.ir.nodes, change), output="balanced_shift"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--rscript", default="auto")
    args = parser.parse_args()
    table = pq.read_table(args.fixtures / "sales_holdout.parquet").slice(0, 768)
    case = altered_sales(sales(table))
    output = args.output.absolute()
    result = run_job(case, "duckdb", "polars", output, args.rscript, True)
    assert result["passed"] and result["output_rows"] == case.expected.num_rows, result
    request = ef.VerificationRequest.model_validate_json((output / "request.json").read_bytes())
    (candidate,) = request.outputs
    altered = ef.read_table(candidate.artifact)
    baseline = dict(
        zip(case.expected["row_id"].to_pylist(), case.expected["net"].to_pylist(), strict=True)
    )
    shifted = dict(zip(altered["row_id"].to_pylist(), altered["net"].to_pylist(), strict=True))
    changes = sorted(
        shifted[key] - value for key, value in baseline.items() if shifted[key] != value
    )
    assert len(changes) == 2 and str(changes[0]) == "-0.0100" and str(changes[1]) == "0.0100", (
        changes
    )
    assert sum(baseline.values()) == sum(shifted.values())
    publish_json(
        {**result, "changed_rows": len(changes), "same_total": True}, output / "cent-summary.json"
    )


if __name__ == "__main__":
    main()
