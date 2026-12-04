"""Declared native transformations and independently calculated acceptance references."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

import pyarrow as pa

import equiframe as ef
from equiframe.values import DecimalValue, StringValue

INT = ef.IntegerType(bits=64, signed=True)
TEXT = ef.StringType()
DAY = ef.DateType()
POLICY = ef.ComparisonPolicy(
    index="ignore", justification="Business identity is carried by the declared output columns."
)


@dataclass(frozen=True)
class AcceptanceCase:
    name: str
    contract: ef.Contract
    ir: ef.RelationalPlan
    faulty_ir: ef.RelationalPlan
    expected: pa.Table
    inputs: dict[str, pa.Table]


def col(name, dtype, *, nullable=False, unit="units"):
    return ef.ColumnSpec(
        name=name,
        logical_type=dtype,
        nullable=nullable,
        null_policy=ef.NullPolicy(representations=("null",)),
        numeric_policy=ef.NumericPolicy(comparison="exact", unit=unit)
        if isinstance(dtype, (ef.IntegerType, ef.DecimalType))
        else None,
        temporal_policy=ef.DatePolicy(closed="both") if isinstance(dtype, ef.DateType) else None,
    )


def contract(name, family, inputs, output, keys, *, nullable_key=False):
    def table(label, columns, key=()):
        return ef.TableSpec(
            name=label,
            schema_spec=ef.TableSchema(
                columns=tuple(columns),
                keys=key,
                multiplicity="preserve",
                order=ef.IgnoredOrder(),
            ),
        )

    output_key = ef.KeySpec(
        name="identity",
        columns=keys,
        unique=True,
        incomplete="allow" if nullable_key else "reject",
        scope=ef.TableKeyScope(),
    )
    return ef.Contract(
        schema_version="1.0",
        contract_id=f"maturity.{name}",
        revision=1,
        family=family,
        inputs=tuple(table(label, columns) for label, columns in inputs.items()),
        output=table("output", output, (output_key,)),
        preconditions=(),
        rules=(
            ef.RuleSpec(
                rule_id="output_schema",
                revision=1,
                required=True,
                severity="error",
                specification=ef.SchemaCheck(table="output"),
            ),
            ef.RuleSpec(
                rule_id="output_key",
                revision=1,
                required=True,
                severity="error",
                specification=ef.KeyCheck(table="output", key="identity"),
            ),
        ),
    )


def procurement(table):
    money = ef.DecimalType(precision=22, scale=2)
    total = ef.DecimalType(precision=27, scale=2)
    grain = ("buyer", "currency")
    group_columns = [col(name, TEXT, nullable=True) for name in grain]
    columns = [
        col("ocid", TEXT),
        col("award_id", TEXT),
        col("day", DAY),
        *group_columns,
        col("amount", money, nullable=True, unit="currency_units"),
    ]
    outputs = [
        *group_columns,
        col("total", total, nullable=True, unit="currency_units"),
        col("awards", INT, unit="records"),
    ]
    declared = contract(
        "procurement", "aggregations", {"awards": columns}, outputs, grain, nullable_key=True
    )
    scan = ef.Scan(node_id="source", table="awards")
    group = ef.Aggregate(
        node_id="totals",
        source="source",
        group_by=grain,
        null_groups="retain",
        empty_sum="null",
        measures=(
            ef.Measure(
                name="total",
                operation="sum",
                column="amount",
                logical_type=total,
                unit="currency_units",
            ),
            ef.Measure(name="awards", operation="count_rows", logical_type=INT, unit="records"),
        ),
    )
    amounts = defaultdict(list)
    for row in table.to_pylist():
        amounts[row["buyer"], row["currency"]].append(row["amount"])
    values = []
    for (buyer, currency), items in amounts.items():
        known = [value for value in items if value is not None]
        values.append(
            {
                "buyer": buyer,
                "currency": currency,
                "total": sum(known) if known else None,
                "awards": len(items),
            }
        )
    expected = pa.Table.from_pylist(
        values,
        schema=pa.schema(
            [
                ("buyer", pa.string()),
                ("currency", pa.string()),
                ("total", pa.decimal128(27, 2)),
                ("awards", pa.int64()),
            ]
        ),
    )
    chosen = next(item["buyer"] for item in values if item["buyer"] is not None)
    drop = ef.Filter(
        node_id="lost_entity",
        source="totals",
        predicate=ef.Boolean(
            operation="or",
            arguments=(
                ef.IsNull(argument=ef.Column(name="buyer")),
                ef.Compare(
                    operation="ne",
                    left=ef.Column(name="buyer"),
                    right=ef.LiteralExpression(logical_type=TEXT, value=StringValue(value=chosen)),
                ),
            ),
        ),
    )
    return AcceptanceCase(
        "procurement",
        declared,
        ef.RelationalPlan(nodes=(scan, group), output="totals"),
        ef.RelationalPlan(nodes=(scan, group, drop), output="lost_entity"),
        expected,
        {"awards": table},
    )


def sales(table):
    quantity = ef.DecimalType(precision=12, scale=0)
    price = ef.DecimalType(precision=13, scale=4)
    total = ef.DecimalType(precision=25, scale=4)
    data = [
        {
            **row,
            "quantity": Decimal(row["quantity"]),
            "unit_price": Decimal(row["unit_ticks"]).scaleb(-4),
        }
        for row in table.to_pylist()
    ]
    header = [
        col("row_id", INT),
        col("invoice", TEXT),
        col("product", TEXT),
        col("country", TEXT),
        col("day", DAY),
    ]
    inputs = [
        *header,
        col("quantity", quantity, unit="items"),
        col("unit_price", price, unit="gbp_per_item"),
    ]
    outputs = [*header, col("net", total, unit="gbp")]
    table_types = [
        ("row_id", pa.int64()),
        ("invoice", pa.string()),
        ("product", pa.string()),
        ("country", pa.string()),
        ("day", pa.date32()),
    ]
    converted = pa.Table.from_pylist(
        data,
        schema=pa.schema(
            [
                *table_types,
                ("quantity", pa.decimal128(12, 0)),
                ("unit_price", pa.decimal128(13, 4)),
            ]
        ),
    )
    declared = contract("sales", "nulls_types", {"lines": inputs}, outputs, ("row_id",))
    scan = ef.Scan(node_id="source", table="lines")
    project = ef.Project(
        node_id="line_totals",
        source="source",
        columns=(
            *(
                ef.NamedExpression(name=column.name, expression=ef.Column(name=column.name))
                for column in header
            ),
            ef.NamedExpression(
                name="net",
                expression=ef.Arithmetic(
                    operation="multiply",
                    left=ef.Column(name="quantity"),
                    right=ef.Column(name="unit_price"),
                    logical_type=total,
                    unit="gbp",
                ),
            ),
        ),
    )
    debit_only = ef.Filter(
        node_id="lost_credits",
        source="source",
        predicate=ef.Compare(
            operation="ge",
            left=ef.Column(name="quantity"),
            right=ef.LiteralExpression(
                logical_type=quantity, value=DecimalValue(value="0"), unit="items"
            ),
        ),
    )
    if not any(row["quantity"] < 0 for row in data):
        raise ValueError("The sales curation needs credit lines for the native negative test")
    expected = pa.Table.from_pylist(
        [{**row, "net": row["quantity"] * row["unit_price"]} for row in data],
        schema=pa.schema([*table_types, ("net", pa.decimal128(25, 4))]),
    )
    return AcceptanceCase(
        "sales",
        declared,
        ef.RelationalPlan(nodes=(scan, project), output="line_totals"),
        ef.RelationalPlan(
            nodes=(scan, debit_only, project.model_copy(update={"source": "lost_credits"})),
            output="line_totals",
        ),
        expected,
        {"lines": converted},
    )


def inventory(table, training):
    species = sorted({value for value in training["species"].to_pylist() if value is not None})
    dictionary = {label: index for index, label in enumerate(species, 1)}
    catalogue = pa.table(
        {
            "label": pa.array(species, type=pa.string()),
            "species_id": pa.array(list(dictionary.values()), type=pa.int64()),
        }
    )
    left = [
        col("tree_id", INT),
        col("survey_day", DAY),
        col("borough", INT),
        col("species", TEXT, nullable=True),
        col("diameter", INT, nullable=True),
        col("status", TEXT, nullable=True),
    ]
    right = [col("label", TEXT), col("species_id", INT)]
    columns = [
        *left,
        col("right.label", TEXT, nullable=True),
        col("right.species_id", INT, nullable=True),
    ]
    declared = contract(
        "inventory", "joins", {"trees": left, "catalogue": right}, columns, ("tree_id",)
    )
    scan = (
        ef.Scan(node_id="trees", table="trees"),
        ef.Scan(node_id="catalogue", table="catalogue"),
    )
    join = ef.EquiJoin(
        node_id="linked",
        left="trees",
        right="catalogue",
        how="left",
        keys=(ef.JoinKey(left="species", right="label"),),
        null_keys="never",
        cardinality="many_to_one",
    )
    values = []
    for row in table.to_pylist():
        identity = dictionary.get(row["species"])
        values.append(
            {
                **row,
                "right.label": row["species"] if identity is not None else None,
                "right.species_id": identity,
            }
        )
    if all(row["right.species_id"] is not None for row in values):
        raise ValueError(
            "The inventory curation needs unnamed or new species for a left-join negative test"
        )
    expected = pa.Table.from_pylist(
        values,
        schema=pa.schema(
            [
                *table.schema,
                ("right.label", pa.string()),
                ("right.species_id", pa.int64()),
            ]
        ),
    )
    return AcceptanceCase(
        "inventory",
        declared,
        ef.RelationalPlan(nodes=(*scan, join), output="linked"),
        ef.RelationalPlan(nodes=(*scan, join.model_copy(update={"how": "inner"})), output="linked"),
        expected,
        {"trees": table, "catalogue": catalogue},
    )
