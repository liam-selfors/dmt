# hotdocs-criterion: sha256:e4cbc98f56212ffb5028f78ea399254cbceac1c52b729223da1409fb237e1073
"""AC-DBX-008: Databricks string literals use backslash escapes, and the
column/table comment renderers write descriptions through them."""

import importlib.util
import os
import sys
from pathlib import Path

import sqlglot

import dialect_databricks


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
        p for p in Path(dialect_databricks.__file__).resolve().parents if p.name == "gen"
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


BS = "\\"


def _fixture():
    mt = _manifest_types()
    note = mt.Column(name="note", type="string", description="a" + BS + "b")
    o = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="it's",
        columns=[note],
        original_file_path="models/orders.yml",
    )
    return o, note


def _parses(sql):
    parsed = sqlglot.parse(sql, read="databricks")
    assert parsed, sql
    assert all(e is not None for e in parsed), sql


def test_ac_dbx_008_string_literals_and_comments():
    d = dialect_databricks.dialect()
    o, note = _fixture()

    # string_literal: backslash escapes, never a raw newline
    lit_quote = d.string_literal("it's")
    lit_bs = d.string_literal("a" + BS + "b")
    lit_nl = d.string_literal("a\nb")
    assert lit_quote == "'it" + BS + "'s'"
    assert lit_bs == "'a" + BS + BS + "b'"
    assert lit_nl == "'a" + BS + "nb'"
    for lit in (lit_quote, lit_bs, lit_nl):
        assert "\n" not in lit
        _parses("SELECT " + lit)

    # comment_column
    stmts = d.comment_column(o, note)
    assert list(stmts) == [
        "ALTER TABLE core.orders ALTER COLUMN note COMMENT 'a" + BS + BS + "b'"
    ]
    for s in stmts:
        _parses(s)

    # column_definition and table_options
    col_def = d.column_definition(note)
    assert col_def.endswith(" COMMENT 'a" + BS + BS + "b'"), col_def
    opts = d.table_options(o)
    assert " COMMENT 'it" + BS + "'s'" in opts, opts

    # create_table parses
    create = d.create_table(o, {})
    assert create
    for s in create:
        _parses(s)