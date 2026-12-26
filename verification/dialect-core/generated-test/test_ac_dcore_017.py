# hotdocs-criterion: sha256:4d47e3a8289f505b3b7ba2d3b2907bb62b992f3182cc71dff756548bce576d6e
import importlib.util
import os
import sys
import types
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


def _candidate_gen_dirs():
    dirs = []
    try:
        here = Path(dialect_core.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    try:
        for p in [Path.cwd()] + list(Path.cwd().parents):
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    try:
        for p in Path(__file__).resolve().parents:
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    return dirs


_MT_CACHE = []


def _manifest_types():
    if _MT_CACHE:
        return _MT_CACHE[0]
    mt = None
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Column"):
        mt = existing
    if mt is None:
        for gen in _candidate_gen_dirs():
            base = gen / "manifest-types"
            flat = base / "manifest_types.py"
            pkg = base / "manifest_types" / "__init__.py"
            path = flat if flat.is_file() else pkg
            if path.is_file():
                try:
                    mt = load_module(str(path), "manifest_types")
                    break
                except Exception:
                    mt = None
    if mt is None:
        for mod in list(sys.modules.values()):
            if (
                isinstance(mod, types.ModuleType)
                and hasattr(mod, "Node")
                and hasattr(mod, "Column")
                and hasattr(mod, "manifest_to_dict")
            ):
                mt = mod
                break
    _MT_CACHE.append(mt)
    return mt


def make_column(name, type_, nullable, accepted_values=None):
    kwargs = dict(
        name=name,
        type=type_,
        nullable=nullable,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=accepted_values,
        meta={},
        renamed_from=None,
    )
    mt = _manifest_types()
    if mt is not None:
        return mt.Column(**kwargs)
    kwargs["default_sql"] = False
    kwargs["default_printed"] = None
    return types.SimpleNamespace(**kwargs)


def make_node(columns):
    kwargs = dict(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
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
    mt = _manifest_types()
    if mt is not None:
        return mt.Node(**kwargs)
    return types.SimpleNamespace(**kwargs)


def make_o():
    return make_node([make_column("id", "integer", False)])


def make_nw():
    return make_node(
        [
            make_column("id", "integer", False),
            make_column("status", "string(10)", True, ["new", "done"]),
        ]
    )


def test_ac_dcore_017():
    d = dialect_core.BaseDialect()
    o = make_o()
    nw = make_nw()

    stmts = list(d.rebuild_table(o, nw, {"ck_orders_status_values": "native"}))
    assert stmts[0] == (
        "CREATE TABLE core.orders__dmt_new (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10),\n"
        "  CONSTRAINT ck_orders_status_values CHECK (status IN ('new', 'done'))\n"
        ")"
    )

    d2 = dialect_core.BaseDialect()
    stmts2 = list(d2.rebuild_table(make_o(), make_nw(), {"ck_orders_status_values": "test"}))
    assert stmts2
    for s in stmts2:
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

    nw3 = make_nw()
    nw3.unique_keys = None
    nw3.foreign_keys = None
    nw3.checks = None
    nw3.indexes = None
    nw3.grants = None
    result = d.create_table(nw3, {})
    assert list(result) == [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10)\n"
        ")"
    ]