# hotdocs-criterion: sha256:1ffc3a73f18b63ee8742f856dc83ec3bdec87879572c5c6237462b5f14d3a90b
import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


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
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), "manifest_types")


def _old_node(mt):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[mt.Column(name="id", type="integer", nullable=False)],
    )


def _new_node(mt):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(
                name="status",
                type="string(10)",
                nullable=True,
                accepted_values=["new", "done"],
            ),
        ],
    )


def test_rebuild_table_native_accepted_values_check():
    mt = _manifest_types()
    d = dialect_core.BaseDialect()
    o = _old_node(mt)
    nw = _new_node(mt)
    result = d.rebuild_table(o, nw, {"ck_orders_status_values": "native"})
    assert isinstance(result, list)
    assert result[0] == (
        "CREATE TABLE core.orders__dmt_new (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10),\n"
        "  CONSTRAINT ck_orders_status_values CHECK (status IN ('new', 'done'))\n"
        ")"
    )


def test_rebuild_table_test_mode_has_no_check():
    mt = _manifest_types()
    d = dialect_core.BaseDialect()
    o = _old_node(mt)
    nw = _new_node(mt)
    result = d.rebuild_table(o, nw, {"ck_orders_status_values": "test"})
    assert isinstance(result, list)
    assert result
    for statement in result:
        assert "CHECK" not in statement


def test_normalize_default():
    d = dialect_core.BaseDialect()
    inputs = [
        "nextval('s'::regclass)",
        "f(1, '1,1'::text)",
        "'x'::character varying(10)",
        "( 0 )",
        "(1 + 2) * (3 + 4)",
        "(CURRENT_DATE)",
    ]
    expected = [
        "nextval('s'::regclass)",
        "f(1, '1,1'::text)",
        "'x'",
        "0",
        "(1 + 2) * (3 + 4)",
        "current_date",
    ]
    assert [d.normalize_default(raw) for raw in inputs] == expected


def test_logical_type_fallbacks():
    d = dialect_core.BaseDialect()
    assert d.logical_type("DOUBLE PRECISION") == "float64"
    assert d.logical_type("TIMESTAMP WITH TIME ZONE") == "timestamp_tz"


def test_create_table_with_none_list_fields():
    mt = _manifest_types()
    d = dialect_core.BaseDialect()
    nw = _new_node(mt)
    nw.unique_keys = None
    nw.foreign_keys = None
    nw.checks = None
    nw.indexes = None
    nw.grants = None
    result = d.create_table(nw, {})
    assert isinstance(result, list)
    assert result == [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10)\n"
        ")"
    ]