# hotdocs-criterion: sha256:82eba8229e8d6fa32595092da4e277ea3d2e225116bb02662cf288f5cf61a0fa
"""AC-PLAN-031 (R-PLAN-016): an identity add_column rebuild on duckdb is safe."""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dirs():
    starts = []
    mf = getattr(migration_planner, "__file__", None)
    if mf:
        starts.append(Path(mf).resolve())
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    found = []
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in found:
                found.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in found:
                found.append(cand)
    return found


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if path is None:
            return existing
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    if path is None:
        pytest.fail("could not locate dependency " + slug)
    return load_module(path, module_name)


def duckdb_dialect():
    errors = []
    try:
        reg = load_dep("dialect-registry")
    except BaseException as e:  # noqa: BLE001
        reg = None
        errors.append("dialect-registry: " + repr(e))
    names = ("get_dialect", "dialect_for", "load_dialect", "make_dialect",
             "resolve_dialect", "create_dialect", "dialect_for_adapter",
             "dialect_for_target", "dialect")
    if reg is not None:
        for fname in names:
            fn = getattr(reg, fname, None)
            if not callable(fn):
                continue
            for arg in ("duckdb", {"type": "duckdb"}, {"type": "duckdb", "schema": "main"}):
                try:
                    d = fn(arg)
                except Exception as e:  # try the next shape
                    errors.append(fname + ": " + repr(e))
                    continue
                if d is not None and getattr(d, "name", None) == "duckdb":
                    return d
    try:
        duck = load_dep("dialect-duckdb")
    except BaseException as e:  # noqa: BLE001
        pytest.fail("could not obtain the duckdb dialect: " + "; ".join(errors + [repr(e)]))
    for attr in dir(duck):
        obj = getattr(duck, attr)
        if isinstance(obj, type) and getattr(obj, "name", None) == "duckdb":
            try:
                return obj()
            except Exception as e:
                errors.append(attr + ": " + repr(e))
    pytest.fail("could not obtain the duckdb dialect: " + "; ".join(errors))


def column(name, type_, nullable=True, identity=False, physical=None):
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": identity, "description": "", "classification": None,
            "tags": [], "accepted_values": None,
            "meta": ({"physical_type": physical} if physical else {}),
            "renamed_from": None}


def node(unique_id, resource_type, package, columns, path):
    return {"unique_id": unique_id, "resource_type": resource_type, "package": package,
            "name": "t", "database": None, "schema": "main", "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None,
            "meta": {}, "columns": columns,
            "primary_key": {"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
            "unique_keys": [], "foreign_keys": [], "checks": [], "indexes": [],
            "physical": {}, "grants": [], "renamed_from": None,
            "original_file_path": path}


def build(seq_nullable):
    mt = load_dep("manifest-types")
    desired_node = node("entity.shop.t", "entity", "shop", [
        column("id", "bigint", nullable=False),
        column("name", "string"),
        column("seq", "bigint", nullable=seq_nullable, identity=True),
    ], "models/t.yml")
    catalog_node = node("table.main.t", "table", None, [
        column("id", "bigint", nullable=False, physical="BIGINT"),
        column("name", "string", physical="VARCHAR"),
    ], None)
    manifest = mt.manifest_from_dict({
        "metadata": mt.new_metadata(), "project_name": "shop", "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": desired_node},
    })
    catalog = mt.manifest_from_dict({
        "metadata": mt.new_metadata(), "project_name": None, "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.main.t": catalog_node},
    })
    return manifest, catalog


def _reason_texts(step):
    texts = [str(field(step, "description"))]
    try:
        reasons = field(step, "reasons") or []
    except (KeyError, AttributeError):
        reasons = []
    for r in reasons:
        texts.append(str(field(r, "message")))
        texts.append(repr(field(r, "detail")))
    return texts


def test_identity_not_null_add_column_rebuild_is_safe():
    manifest, catalog = build(seq_nullable=False)
    p = migration_planner.plan(manifest, catalog, duckdb_dialect())
    steps = list(field(p, "steps"))
    groups = migration_planner.group_steps(steps)

    rebuilds = [g for g in groups if field(g, "kind") == "rebuild_table"]
    assert len(rebuilds) == 1, [(field(s, "kind"), field(s, "sql")) for s in steps]
    g = rebuilds[0]
    assert field(g, "unique_id") == "entity.shop.t"
    assert field(g, "classification") == "safe"

    rebuild_steps = [s for s in steps if field(s, "kind") == "rebuild_table"]
    assert rebuild_steps
    for s in rebuild_steps:
        assert field(s, "classification") == "safe"
        assert field(s, "relation_key") == "main.t"
        assert field(s, "unique_id") == "entity.shop.t"
    for s in field(g, "steps"):
        assert field(s, "classification") == "safe"

    reason = "add_column not supported on duckdb"
    texts = []
    for s in rebuild_steps:
        texts += _reason_texts(s)
    texts += [str(w) for w in field(p, "warnings")]
    assert any(reason in t for t in texts), texts

    assert field(p, "has_destructive") is False
    assert not any(field(s, "classification") == "destructive" for s in steps)


def test_identity_nullable_add_column_is_not_rebuilt():
    manifest, catalog = build(seq_nullable=True)
    p = migration_planner.plan(manifest, catalog, duckdb_dialect())
    steps = list(field(p, "steps"))

    assert not any(field(s, "kind") == "rebuild_table" for s in steps), \
        [(field(s, "kind"), field(s, "sql")) for s in steps]

    add = [s for s in steps if field(s, "kind") == "add_column"]
    sqls = [field(s, "sql") for s in add]
    assert len(add) == 2, sqls
    for s in add:
        assert field(s, "relation_key") == "main.t"
        assert field(s, "unique_id") == "entity.shop.t"
    assert sqls[0].strip().upper().startswith("CREATE SEQUENCE"), sqls
    second = sqls[1].strip().upper()
    assert second.startswith("ALTER TABLE"), sqls
    assert "ADD COLUMN" in second, sqls
    assert "SEQ" in second, sqls

    groups = migration_planner.group_steps(steps)
    add_groups = [g for g in groups if field(g, "kind") == "add_column"]
    assert len(add_groups) == 1