# hotdocs-criterion: sha256:78605c26f1af08cbbc4593d5aa6c3a5b68931b429e14a355b6347c684935ac41
"""AC-BQ-009: BigQuery string literals, comments, labels and grants use
backslash escapes and parse as BigQuery SQL (covers R-BQ-003)."""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_bigquery


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


@pytest.fixture
def d():
    return dialect_bigquery.dialect()


@pytest.fixture
def mt(d):
    # Create the dialect first so the shared manifest_types copy is reused.
    return _manifest_types()


LABELS = {"labels": {'k"': "v"}}


def _node(mt, physical):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        description="it's",
        physical=physical,
        original_file_path="models/orders.yml",
    )


def _grant(mt):
    return mt.Grant(privilege="select", to=['user:a"b@x.com'])


EXPECTED_LITERALS = {
    "it's": "'it\\'s'",
    "a\\b": "'a\\\\b'",
    "a\nb": "'a\\nb'",
}
EXPECTED_COMMENT = ["ALTER TABLE core.orders SET OPTIONS (description='it\\'s')"]
EXPECTED_LABELS = 'labels=[("k\\"", "v")]'
EXPECTED_GRANT = [
    'GRANT `roles/bigquery.dataViewer` ON TABLE core.orders TO "user:a\\"b@x.com"'
]


def test_string_literal_uses_backslash_escapes(d):
    for value, expected in EXPECTED_LITERALS.items():
        result = d.string_literal(value)
        assert result == expected
        assert "\n" not in result


def test_comment_table_uses_set_options(d, mt):
    o = _node(mt, {"bigquery": LABELS})
    assert list(d.comment_table(o)) == EXPECTED_COMMENT


def test_table_options_contains_escaped_labels(d, mt):
    outputs = []
    for physical in ({"bigquery": LABELS}, dict(LABELS)):
        try:
            outputs.append(d.table_options(_node(mt, physical)))
        except Exception as exc:  # the other physical shape may be rejected
            outputs.append("<error: " + repr(exc) + ">")
    assert any(EXPECTED_LABELS in out for out in outputs), outputs


def test_grant_uses_role_and_double_quoted_principal(d, mt):
    o = _node(mt, {"bigquery": LABELS})
    assert list(d.grant(o, _grant(mt))) == EXPECTED_GRANT


def test_every_statement_parses_with_sqlglot_bigquery(d, mt):
    import sqlglot
    from sqlglot.errors import ErrorLevel

    o = _node(mt, {"bigquery": LABELS})
    statements = []
    for value in EXPECTED_LITERALS:
        statements.append("SELECT " + d.string_literal(value))
    statements.extend(d.comment_table(o))
    statements.extend(d.grant(o, _grant(mt)))
    assert statements
    for stmt in statements:
        parsed = sqlglot.parse(stmt, read="bigquery", error_level=ErrorLevel.RAISE)
        assert parsed and all(p is not None for p in parsed), stmt