# hotdocs-criterion: sha256:ee2e629e1dfa6eba49203bf29bec88e5ab09a519e2e227ce0f50179e0e82ef6c
import importlib.util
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


def _candidate_roots():
    roots = []
    try:
        for p in Path(dialect_core.__file__).resolve().parents:
            if p.name == "gen":
                roots.append(p.parent)
            roots.append(p)
    except Exception:
        pass
    try:
        for p in Path(__file__).resolve().parents:
            roots.append(p)
    except Exception:
        pass
    try:
        cwd = Path.cwd().resolve()
        roots.append(cwd)
        roots.extend(cwd.parents)
    except Exception:
        pass
    seen = []
    for r in roots:
        if r not in seen:
            seen.append(r)
    return seen


def _find_dependency_path(slug):
    module_name = slug.replace("-", "_")
    for root in _candidate_roots():
        base = root / "gen" / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _load_manifest_types():
    module_name = "manifest_types"
    path = _find_dependency_path("manifest-types")
    if path is None:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    try:
        return load_module(str(path), module_name)
    except Exception:
        return None


def _column(mt, **kw):
    full = {
        "name": None, "type": None, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }
    full.update(kw)
    if mt is not None and hasattr(mt, "Column"):
        return mt.Column(**full)
    full["default_sql"] = False
    full["default_printed"] = None
    return SimpleNamespace(**full)


def _node(mt, columns):
    full = {
        "unique_id": "entity.shop.orders", "resource_type": "entity",
        "package": "shop", "name": "orders", "database": None,
        "schema": "core", "source_name": None, "description": "",
        "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": None, "unique_keys": [],
        "foreign_keys": [], "checks": [], "indexes": [], "physical": {},
        "grants": [], "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }
    if mt is not None and hasattr(mt, "Node"):
        return mt.Node(**full)
    return SimpleNamespace(**full)


def _old(mt):
    return _node(mt, [_column(mt, name="id", type="integer", nullable=False)])


def _new(mt):
    return _node(mt, [
        _column(mt, name="id", type="integer", nullable=False),
        _column(mt, name="status", type="string(10)", nullable=True,
                accepted_values=["new", "done"]),
    ])


def test_ac_dcore_017():
    mt = _load_manifest_types()
    d = dialect_core.BaseDialect()
    o = _old(mt)
    nw = _new(mt)

    stmts = d.rebuild_table(o, nw, {"ck_orders_status_values": "native"})
    assert isinstance(stmts, list)
    assert stmts[0] == (
        "CREATE TABLE core.orders__dmt_new (\n"
        "  id INTEGER NOT NULL,\n"
        "  status VARCHAR(10),\n"
        "  CONSTRAINT ck_orders_status_values CHECK (status IN ('new', 'done'))\n"
        ")"
    )

    stmts = d.rebuild_table(_old(mt), _new(mt), {"ck_orders_status_values": "test"})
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

    nw2 = _new(mt)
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