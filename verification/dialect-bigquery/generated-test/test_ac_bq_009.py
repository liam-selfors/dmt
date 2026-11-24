# hotdocs-criterion: sha256:bd504e564689e16c93f1f19bb4cb72c7ee59d3b00410067b51af4c8de8bf1366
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _node_and_grant():
    mt = _load_dependency("manifest-types")
    node = mt.Node(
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
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )
    grant = mt.Grant(privilege="select", to=['user:a"b@x.com'])
    node.grants = [grant]
    return node, grant


def _parses(sql):
    parsed = sqlglot.parse_one(sql, read="bigquery")
    assert parsed is not None, sql


def test_ac_bq_009_backslash_escaped_string_literals_and_renderers():
    d = dialect_bigquery.dialect()
    o, g = _node_and_grant()

    # string_literal: backslash escapes, never a doubled quote, no raw newline
    lit1 = d.string_literal("it's")
    lit2 = d.string_literal("a\\b")
    lit3 = d.string_literal("a\nb")
    assert lit1 == "'it\\'s'"
    assert lit2 == "'a\\\\b'"
    assert lit3 == "'a\\nb'"
    for lit in (lit1, lit2, lit3):
        assert "\n" not in lit
    assert "''" not in lit1

    # comment_table
    comment = d.comment_table(o)
    assert list(comment) == ["ALTER TABLE core.orders SET OPTIONS (description='it\\'s')"]

    # table_options
    opts = d.table_options(o)
    assert 'labels=[("k\\"", "v")]' in opts

    # grant
    grants = d.grant(o, g)
    assert list(grants) == [
        'GRANT `roles/bigquery.dataViewer` ON TABLE core.orders TO "user:a\\"b@x.com"'
    ]

    # every statement parses with sqlglot read="bigquery"
    for lit in (lit1, lit2, lit3):
        _parses("SELECT " + lit)
    for stmt in comment:
        _parses(stmt)
    _parses("CREATE TABLE core.orders (id INT64)" + opts)
    for stmt in grants:
        _parses(stmt)