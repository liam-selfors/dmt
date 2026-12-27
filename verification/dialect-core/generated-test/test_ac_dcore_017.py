# hotdocs-criterion: sha256:31f38a6e9323d6ac2f97247e0095caf907b1ff4e707510171f020f9e1c51745b
import importlib.util
import sys
from pathlib import Path

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
    )
    return o, nw


def test_rebuild_table_native_check_first_statement():
    d = dialect_core.BaseDialect()
    o, nw = _nodes()
    stmts = d.rebuild_table(o, nw, {"ck_orders_status_values": "native"})
    assert isinstance(stmts, list)
    assert stmts[0] == (
        "CREATE TABLE core.orders__dmt_new (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10),\n"
        "  CONSTRAINT ck_orders_status_values CHECK (status IN ('new', 'done'))\n"
        ")"
    )


def test_rebuild_table_test_mode_has_no_check():
    d = dialect_core.BaseDialect()
    o, nw = _nodes()
    stmts = d.rebuild_table(o, nw, {"ck_orders_status_values": "test"})
    assert isinstance(stmts, list)
    assert stmts
    for s in stmts:
        assert "CHECK" not in s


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
    assert [d.normalize_default(x) for x in inputs] == expected


def test_logical_type_aliases():
    d = dialect_core.BaseDialect()
    assert d.logical_type("DOUBLE PRECISION") == "float64"
    assert d.logical_type("TIMESTAMP WITH TIME ZONE") == "timestamp_tz"


def test_create_table_none_list_fields_read_as_empty():
    d = dialect_core.BaseDialect()
    _, nw = _nodes()
    nw.unique_keys = None
    nw.foreign_keys = None
    nw.checks = None
    nw.indexes = None
    nw.grants = None
    stmts = d.create_table(nw, {})
    assert stmts == [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10)\n"
        ")"
    ]