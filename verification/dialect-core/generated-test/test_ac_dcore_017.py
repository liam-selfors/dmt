# hotdocs-criterion: sha256:81443c7c7f0914a74845ed1a8e1855c035d5aec5f9434745aad2bab99ef8c4f6
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_gens():
    seen = []
    starts = []
    try:
        starts.append(Path(dialect_core.__file__).resolve())
    except Exception:
        pass
    try:
        starts.append(Path(__file__).resolve())
    except Exception:
        pass
    starts.append(Path.cwd().resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Column"):
        return existing
    for gen in _candidate_gens():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            try:
                return load_module(str(path), "manifest_types")
            except Exception:
                continue
    return None


def _column(mt, **kw):
    if mt is not None:
        return mt.Column(**kw)
    base = dict(name=None, type=None, nullable=True, default=None, identity=False,
                description="", classification=None, tags=[], accepted_values=None,
                meta={}, renamed_from=None, default_sql=False, default_printed=None)
    base.update(kw)
    return SimpleNamespace(**base)


def _node(mt, **kw):
    if mt is not None:
        return mt.Node(**kw)
    base = dict(unique_id=None, resource_type="entity", package=None, name=None,
                database=None, schema=None, source_name=None, description="",
                subject_area=None, tags=[], owner=None, meta={}, columns=[],
                primary_key=None, unique_keys=[], foreign_keys=[], checks=[],
                indexes=[], physical={}, grants=[], renamed_from=None,
                original_file_path=None)
    base.update(kw)
    return SimpleNamespace(**base)


def make_o(mt):
    return _node(
        mt,
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        description="",
        columns=[_column(mt, name="id", type="integer", nullable=False, description="")],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
    )


def make_nw(mt):
    return _node(
        mt,
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        description="",
        columns=[
            _column(mt, name="id", type="integer", nullable=False, description=""),
            _column(
                mt,
                name="status",
                type="string(10)",
                nullable=True,
                description="",
                accepted_values=["new", "done"],
            ),
        ],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
    )


def test_ac_dcore_017():
    mt = _manifest_types()
    d = dialect_core.BaseDialect()

    stmts = d.rebuild_table(make_o(mt), make_nw(mt), {"ck_orders_status_values": "native"})
    assert isinstance(stmts, list)
    assert stmts[0] == (
        "CREATE TABLE core.orders__dmt_new (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10),\n"
        "  CONSTRAINT ck_orders_status_values CHECK (status IN ('new', 'done'))\n"
        ")"
    )

    stmts = d.rebuild_table(make_o(mt), make_nw(mt), {"ck_orders_status_values": "test"})
    assert isinstance(stmts, list)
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

    nw2 = make_nw(mt)
    nw2.unique_keys = None
    nw2.foreign_keys = None
    nw2.checks = None
    nw2.indexes = None
    nw2.grants = None
    result = d.create_table(nw2, {})
    assert list(result) == [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10)\n"
        ")"
    ]