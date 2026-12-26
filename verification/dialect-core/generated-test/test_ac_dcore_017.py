# hotdocs-criterion: sha256:31b8a8458b85f14d7f8fc43b22db110cc54ef5f3cdb36e48670a1e6d58067ed4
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _nodes():
    mt = _load_dependency("manifest-types")
    o = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[mt.Column(name="id", type="integer", nullable=False)],
        primary_key=None,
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
    )
    return o, nw


def test_ac_dcore_017():
    d = dialect_core.BaseDialect()
    o, nw = _nodes()

    stmts = list(d.rebuild_table(o, nw, {"ck_orders_status_values": "native"}))
    assert stmts[0] == (
        "CREATE TABLE core.orders__dmt_new (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10),\n"
        "  CONSTRAINT ck_orders_status_values CHECK (status IN ('new', 'done'))\n"
        ")"
    )

    stmts = list(d.rebuild_table(o, nw, {"ck_orders_status_values": "test"}))
    assert stmts
    for s in stmts:
        assert "CHECK" not in s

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

    assert d.logical_type("DOUBLE PRECISION") == "float64"
    assert d.logical_type("TIMESTAMP WITH TIME ZONE") == "timestamp_tz"

    nw.unique_keys = None
    nw.foreign_keys = None
    nw.checks = None
    nw.indexes = None
    nw.grants = None
    result = list(d.create_table(nw, {}))
    assert result == [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10)\n"
        ")"
    ]