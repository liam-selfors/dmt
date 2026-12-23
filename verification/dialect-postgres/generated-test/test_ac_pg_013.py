# hotdocs-criterion: sha256:39d3bbe6ffc7d29b87682e6fa29233eee33dc721f72c371dafe2ec71a50da415
"""AC-PG-013: every PostgreSQL introspection query ends in a deterministic ORDER BY.

Given dialect() and introspection_queries(["core"])
When each of the six queries is parsed with sqlglot.parse_one(sql, read="postgres")
Then each has an ORDER BY at its top level, with 2 sort expressions for tables,
3 for columns and checks, and 4 for key_constraints, foreign_keys and indexes,
and the first two sort expressions of every query are the schema name and the
table name it selects.
"""

import re

import pytest
import sqlglot
from sqlglot import exp

import dialect_postgres


EXPECTED_SORT_COUNTS = {
    "tables": 2,
    "columns": 3,
    "checks": 3,
    "key_constraints": 4,
    "foreign_keys": 4,
    "indexes": 4,
}


def _norm(expression):
    text = expression.sql(dialect="postgres")
    return re.sub(r"\s+", "", text).lower()


def _projections(tree):
    selects = getattr(tree, "selects", None)
    if selects:
        return list(selects)
    # Fall back to the left-most SELECT of a set operation.
    node = tree
    while isinstance(node, exp.SetOperation if hasattr(exp, "SetOperation") else exp.Union):
        node = node.this
    return list(getattr(node, "selects", []) or [])


def _projection_index(projections, name):
    for i, proj in enumerate(projections):
        if (proj.alias_or_name or "").lower() == name:
            return i
    return None


def _sort_matches(sort_item, projections, name):
    target = sort_item.this if isinstance(sort_item, exp.Ordered) else sort_item
    idx = _projection_index(projections, name)
    assert idx is not None, "query does not select a column named " + repr(name)
    proj = projections[idx]

    # Positional reference: ORDER BY 1, 2, ...
    if isinstance(target, exp.Literal) and not target.is_string:
        try:
            return int(target.this) == idx + 1
        except ValueError:
            return False

    # Reference to the output column by its name/alias.
    if isinstance(target, exp.Column) and not target.table and target.name.lower() == name:
        return True

    # The very expression the projection selects.
    underlying = proj.unalias() if isinstance(proj, exp.Alias) else proj
    if _norm(target) == _norm(underlying):
        return True
    return False


@pytest.fixture(scope="module")
def queries():
    d = dialect_postgres.dialect()
    result = d.introspection_queries(["core"])
    assert isinstance(result, dict)
    return result


def test_all_six_queries_present(queries):
    for name in EXPECTED_SORT_COUNTS:
        assert name in queries, "missing introspection query " + repr(name)


@pytest.mark.parametrize("query_name", sorted(EXPECTED_SORT_COUNTS))
def test_top_level_order_by(queries, query_name):
    sql = queries[query_name]
    assert isinstance(sql, str) and sql.strip()
    tree = sqlglot.parse_one(sql, read="postgres")

    order = tree.args.get("order")
    assert order is not None, query_name + " has no top-level ORDER BY:\n" + sql

    sort_items = list(order.expressions)
    assert len(sort_items) == EXPECTED_SORT_COUNTS[query_name], (
        query_name
        + " ORDER BY has "
        + repr(len(sort_items))
        + " sort expressions, expected "
        + repr(EXPECTED_SORT_COUNTS[query_name])
        + ": "
        + order.sql(dialect="postgres")
    )

    projections = _projections(tree)
    assert projections, query_name + " selects no columns"

    assert _sort_matches(sort_items[0], projections, "table_schema"), (
        query_name
        + " first sort expression is not the selected schema name: "
        + sort_items[0].sql(dialect="postgres")
    )
    assert _sort_matches(sort_items[1], projections, "table_name"), (
        query_name
        + " second sort expression is not the selected table name: "
        + sort_items[1].sql(dialect="postgres")
    )