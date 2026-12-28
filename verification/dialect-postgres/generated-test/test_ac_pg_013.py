# hotdocs-criterion: sha256:7f15efa82520050704c5e0738b7040775cb8452d566767c4c73036695240a77f
"""AC-PG-013: every core introspection query ends in a top-level ORDER BY of
the schema name, the table name, then the constraint or index name, then the
ordinal position when it has one."""

import pytest
import sqlglot
from sqlglot import exp

import dialect_postgres


EXPECTED_COUNTS = {
    "tables": 2,
    "columns": 3,
    "checks": 3,
    "key_constraints": 4,
    "foreign_keys": 4,
    "indexes": 4,
}


def _queries():
    d = dialect_postgres.dialect()
    queries = d.introspection_queries(["core"])
    assert isinstance(queries, dict)
    return queries


def _projections(node):
    """The select-list expressions of the outermost query (left arm of a set op)."""
    current = node
    while isinstance(current, (exp.Union, exp.Except, exp.Intersect)):
        current = current.this
    while isinstance(current, exp.Subquery):
        current = current.this
    if isinstance(current, exp.Select):
        return list(current.expressions)
    return []


def _norm(e):
    return e.sql(dialect="postgres").strip().lower()


def _refers_to(sort_expr, output_name, projections):
    """True when sort_expr is the output column named output_name, by alias,
    ordinal, or the projection's own expression."""
    target = output_name.lower()
    if isinstance(sort_expr, exp.Ordered):
        sort_expr = sort_expr.this
    # By name (alias reference, or a column of that name).
    if isinstance(sort_expr, exp.Column) and sort_expr.name.lower() == target:
        return True
    # By ordinal position.
    if isinstance(sort_expr, exp.Literal) and not sort_expr.is_string:
        try:
            idx = int(sort_expr.this) - 1
        except ValueError:
            idx = -1
        if 0 <= idx < len(projections):
            return (projections[idx].alias_or_name or "").lower() == target
        return False
    # By the projection's underlying expression.
    for proj in projections:
        if (proj.alias_or_name or "").lower() != target:
            continue
        underlying = proj.this if isinstance(proj, exp.Alias) else proj
        if _norm(underlying) == _norm(sort_expr):
            return True
    return False


def _parse(name):
    queries = _queries()
    assert name in queries, "missing query " + repr(name)
    sql = queries[name]
    assert isinstance(sql, str) and sql.strip()
    parsed = sqlglot.parse_one(sql, read="postgres")
    assert parsed is not None
    return parsed


@pytest.mark.parametrize("name", sorted(EXPECTED_COUNTS))
def test_top_level_order_by_has_expected_sort_count(name):
    parsed = _parse(name)
    order = parsed.args.get("order")
    assert order is not None, name + " has no top-level ORDER BY"
    sort_exprs = list(order.expressions)
    assert len(sort_exprs) == EXPECTED_COUNTS[name], (
        name + ": " + repr([_norm(e) for e in sort_exprs])
    )


@pytest.mark.parametrize("name", sorted(EXPECTED_COUNTS))
def test_first_two_sort_expressions_are_schema_and_table(name):
    parsed = _parse(name)
    order = parsed.args.get("order")
    assert order is not None, name + " has no top-level ORDER BY"
    sort_exprs = list(order.expressions)
    assert len(sort_exprs) >= 2
    projections = _projections(parsed)
    assert _refers_to(sort_exprs[0], "table_schema", projections), (
        name + ": first sort expression " + repr(_norm(sort_exprs[0]))
        + " is not the selected schema name"
    )
    assert _refers_to(sort_exprs[1], "table_name", projections), (
        name + ": second sort expression " + repr(_norm(sort_exprs[1]))
        + " is not the selected table name"
    )