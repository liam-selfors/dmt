# hotdocs-criterion: sha256:cd7d0f2ac74c1315d8891129fb0c73efbbe4d7861b476c14b73c8cb90d805849
import importlib.util
import os
import sys
from pathlib import Path

import sqlglot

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


def _fixture():
    d = dialect_bigquery.dialect()
    mt = _manifest_types()
    g = mt.Grant(privilege="select", to=['user:a"b@x.com'])
    o = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="it's",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={"bigquery": {"labels": {'k"': "v"}}},
        grants=[g],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )
    return d, o, g


def _parses(sql):
    parsed = sqlglot.parse(sql, read="bigquery")
    assert parsed and all(p is not None for p in parsed), sql


def test_string_literal_uses_backslash_escapes():
    d, _, _ = _fixture()
    results = [d.string_literal("it's"), d.string_literal("a\\b"), d.string_literal("a\nb")]
    assert results == ["'it\\'s'", "'a\\\\b'", "'a\\nb'"]
    for r in results:
        assert "\n" not in r
        _parses("SELECT " + r)


def test_comment_table_uses_set_options_with_escaped_description():
    d, o, _ = _fixture()
    stmts = list(d.comment_table(o))
    assert stmts == ["ALTER TABLE core.orders SET OPTIONS (description='it\\'s')"]
    for s in stmts:
        _parses(s)


def test_table_options_contains_double_quoted_labels():
    d, o, _ = _fixture()
    text = d.table_options(o)
    assert 'labels=[("k\\"", "v")]' in text
    _parses("CREATE TABLE core.orders (id INT64)" + text)


def test_grant_uses_role_and_double_quoted_principal():
    d, o, g = _fixture()
    stmts = list(d.grant(o, g))
    assert stmts == [
        'GRANT `roles/bigquery.dataViewer` ON TABLE core.orders TO "user:a\\"b@x.com"'
    ]
    for s in stmts:
        _parses(s)