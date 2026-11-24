# hotdocs-criterion: sha256:bb40368d80d2ba9eeca060bb87d49a3287d9dd9602f31dca78c1776cdfa56c67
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
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), "manifest_types")


BS = "\\"
NL = "\n"


def _build():
    mt = _manifest_types()
    note = mt.Column(
        name="note",
        type="string",
        nullable=True,
        default=None,
        identity=False,
        description="a" + BS + "b",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )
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
        columns=[note],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )
    return o, note


def _parses(sql):
    parsed = sqlglot.parse(sql, read="databricks")
    assert parsed, sql
    assert all(p is not None for p in parsed), sql


def test_ac_dbx_008_string_literal_backslash_escapes():
    d = dialect_databricks.dialect()
    o, note = _build()

    lit1 = d.string_literal("it's")
    lit2 = d.string_literal("a" + BS + "b")
    lit3 = d.string_literal("a" + NL + "b")

    assert lit1 == "'it" + BS + "'s'"
    assert lit2 == "'a" + BS + BS + "b'"
    assert lit3 == "'a" + BS + "nb'"
    for lit in (lit1, lit2, lit3):
        assert NL not in lit

    comments = d.comment_column(o, note)
    expected_comment = (
        "ALTER TABLE core.orders ALTER COLUMN note COMMENT 'a" + BS + BS + "b'"
    )
    assert list(comments) == [expected_comment]

    coldef = d.column_definition(note)
    assert coldef.endswith(" COMMENT 'a" + BS + BS + "b'")

    opts = d.table_options(o)
    assert " COMMENT 'it" + BS + "'s'" in opts

    # Every statement parses with sqlglot's Databricks reader.
    for lit in (lit1, lit2, lit3):
        _parses("SELECT " + lit)
    for stmt in comments:
        _parses(stmt)
    _parses("CREATE TABLE core.orders (" + coldef + ")")
    _parses("CREATE TABLE core.orders (" + coldef + ")" + opts)

    created = d.create_table(o, {})
    assert isinstance(created, list) and created
    for stmt in created:
        _parses(stmt)