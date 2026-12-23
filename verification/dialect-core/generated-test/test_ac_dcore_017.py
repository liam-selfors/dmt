# hotdocs-criterion: sha256:ce69f485ec8d50eef99f52cecac1717fe1d7dc53dc328f47490dca7254e660e2
import copy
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


def _manifest_types():
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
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


def _nodes():
    mt = _manifest_types()
    o = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[mt.Column(name="id", type="integer", nullable=False)],
        primary_key=None,
        original_file_path="models/orders.yml",
    )
    nw = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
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
        primary_key=None,
        original_file_path="models/orders.yml",
    )
    return o, nw


def test_ac_dcore_017():
    d = dialect_core.BaseDialect()
    o, nw = _nodes()

    # rebuild_table with native check
    stmts = d.rebuild_table(
        copy.deepcopy(o), copy.deepcopy(nw), {"ck_orders_status_values": "native"}
    )
    assert isinstance(stmts, list)
    assert stmts[0] == (
        "CREATE TABLE core.orders__dmt_new (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10),\n"
        "  CONSTRAINT ck_orders_status_values CHECK (status IN ('new', 'done'))\n"
        ")"
    )

    # rebuild_table with test-mode check
    stmts = d.rebuild_table(
        copy.deepcopy(o), copy.deepcopy(nw), {"ck_orders_status_values": "test"}
    )
    assert isinstance(stmts, list)
    assert stmts
    for s in stmts:
        assert "CHECK" not in s

    # normalize_default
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
    assert [d.normalize_default(x) for x in inputs] == expected

    # logical_type
    assert d.logical_type("DOUBLE PRECISION") == "float64"
    assert d.logical_type("TIMESTAMP WITH TIME ZONE") == "timestamp_tz"

    # None list fields read as empty
    node = copy.deepcopy(nw)
    node.unique_keys = None
    node.foreign_keys = None
    node.checks = None
    node.indexes = None
    node.grants = None
    stmts = d.create_table(node, {})
    assert stmts == [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10)\n"
        ")"
    ]