# hotdocs-criterion: sha256:347551e951916253f611e28e065fd48f1cdb682957c5b8c575a62a38825fb0e3
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = None
    for p in Path(dialect_core.__file__).resolve().parents:
        if p.name == "gen":
            gen = p
            break
    if gen is None:
        return None
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return None
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


_NODE_FIELDS = dict(
    resource_type="entity", package="shop", name="orders", database=None,
    schema="core", source_name=None, description="", subject_area=None,
    tags=[], owner=None, meta={}, columns=[], primary_key=None,
    unique_keys=[], foreign_keys=[], checks=[], indexes=[], physical={},
    grants=[], renamed_from=None, original_file_path="models/orders.yml",
)


def make_node(database=None):
    mt = _manifest_types()
    kwargs = dict(_NODE_FIELDS)
    kwargs["database"] = database
    kwargs["unique_id"] = "entity.shop.orders"
    for k in ("tags", "columns", "unique_keys", "foreign_keys", "checks",
              "indexes", "grants"):
        kwargs[k] = []
    kwargs["meta"] = {}
    kwargs["physical"] = {}
    if mt is not None and hasattr(mt, "Node"):
        return mt.Node(**kwargs)
    return SimpleNamespace(**kwargs)


def make_column(nullable, default):
    mt = _manifest_types()
    kwargs = dict(
        name="amount", type="decimal(10,2)", nullable=nullable,
        default=default, identity=False, description="",
        classification=None, tags=[], accepted_values=None, meta={},
        renamed_from=None,
    )
    if mt is not None and hasattr(mt, "Column"):
        return mt.Column(**kwargs)
    return SimpleNamespace(**kwargs)


@pytest.fixture
def setup():
    d = dialect_core.BaseDialect()
    o = make_node(None)
    od = make_node("wh")
    amt = make_column(False, "0")
    amt2 = make_column(True, None)
    return d, o, od, amt, amt2


def test_ac_dcore_010_create_schema_and_relation(setup):
    d, o, od, amt, amt2 = setup
    assert d.create_schema("core") == ["CREATE SCHEMA IF NOT EXISTS core"]
    assert d.create_schema("core", "wh") == ["CREATE SCHEMA IF NOT EXISTS wh.core"]
    assert d.relation(od) == "wh.core.orders"


def test_ac_dcore_010_table_renderers(setup):
    d, o, od, amt, amt2 = setup
    assert d.drop_table(o) == ["DROP TABLE core.orders"]
    assert d.rename_table(o, "orders_v2") == [
        "ALTER TABLE core.orders RENAME TO orders_v2"]


def test_ac_dcore_010_column_renderers(setup):
    d, o, od, amt, amt2 = setup
    assert d.add_column(o, amt) == [
        "ALTER TABLE core.orders ADD COLUMN amount DECIMAL(10,2) DEFAULT 0 NOT NULL"]
    assert d.drop_column(o, "amount") == [
        "ALTER TABLE core.orders DROP COLUMN amount"]
    assert d.rename_column(o, "amount", "total") == [
        "ALTER TABLE core.orders RENAME COLUMN amount TO total"]
    assert d.alter_column_type(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET DATA TYPE DECIMAL(10,2)"]
    assert d.alter_column_nullable(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET NOT NULL"]
    assert d.alter_column_nullable(o, amt2) == [
        "ALTER TABLE core.orders ALTER COLUMN amount DROP NOT NULL"]
    assert d.alter_column_default(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET DEFAULT 0"]
    assert d.alter_column_default(o, amt2) == [
        "ALTER TABLE core.orders ALTER COLUMN amount DROP DEFAULT"]


def test_ac_dcore_010_constraints(setup):
    d, o, od, amt, amt2 = setup
    assert d.constraint_body("unique", {"name": "uq", "columns": ["a", "b"]}) == "UNIQUE (a, b)"
    assert d.drop_constraint(o, "unique", "uq") == [
        "ALTER TABLE core.orders DROP CONSTRAINT uq"]


def test_ac_dcore_010_queries(setup):
    d, o, od, amt, amt2 = setup
    assert d.count_query("SELECT 1") == "SELECT COUNT(*) AS dmt_count FROM (SELECT 1) dmt_c"
    assert d.limit_query("SELECT 1", 5) == "SELECT * FROM (SELECT 1) dmt_s LIMIT 5"


def test_ac_dcore_010_validate_physical(setup):
    d, o, od, amt, amt2 = setup
    assert d.validate_physical({}) == []
    assert d.validate_physical({"cluster_by": ["a"], "sort": 1}) == [
        "unknown physical option cluster_by", "unknown physical option sort"]


def test_ac_dcore_010_defaults(setup):
    d, o, od, amt, amt2 = setup
    assert d.render_default("current_timestamp") == "CURRENT_TIMESTAMP"
    assert d.render_default("false") == "FALSE"
    assert d.render_default("42") == "42"
    assert d.normalize_default("('x'::varchar)") == "'x'"
    assert d.normalize_default("(0)") == "0"
    assert d.normalize_default("CURRENT_DATE") == "current_date"
    assert d.normalize_default(None) is None


def test_ac_dcore_010_mode_suffix(setup):
    d, o, od, amt, amt2 = setup
    assert d.mode_suffix("unique", "native") == ""
    assert d.mode_suffix("unique", "informational") == " NOT ENFORCED"