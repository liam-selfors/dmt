# hotdocs-criterion: sha256:e92986bf561703d69e8b7430b4c6b50afb35686501645b8e07e477c04a952972
import importlib.util
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import deploy_executor


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def find_gen():
    here = Path(deploy_executor.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    for p in here.parents:
        cand = p / "gen"
        if (cand / "connectors").is_dir():
            return cand
    for p in [Path.cwd()] + list(Path.cwd().parents):
        cand = p / "gen"
        if (cand / "connectors").is_dir():
            return cand
    raise RuntimeError("cannot locate gen directory")


def load_dep(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def make_target(gen):
    values = dict(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )
    try:
        project_config = load_dep(gen, "project-config")
        cls = getattr(project_config, "TargetConfig", None)
        if cls is not None:
            return cls(**values)
    except Exception:
        pass
    return SimpleNamespace(**values)


def make_manifest(manifest_types):
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    }
    return manifest_types.manifest_from_dict(d)


def make_empty_plan(migration_planner, manifest_types, tmp_path, name):
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": [],
        "summary": {"additive": 0, "safe": 0, "destructive": 0},
        "has_destructive": False,
        "enforcement": {},
        "warnings": [],
        "unmanaged": [],
    }
    path = tmp_path / name
    path.write_text(json.dumps(d), encoding="utf-8")
    return migration_planner.read_plan(str(path))


def audit_tables(conn):
    rows = conn.query(
        "SELECT table_name FROM information_schema.tables "
        "WHERE lower(table_schema) = 'dmt_meta'"
    )
    return {str(r["table_name"]).lower() for r in rows}


def test_ac_exec_002_audit_tables_created_once(tmp_path):
    gen = find_gen()
    connectors = load_dep(gen, "connectors")
    dialect_core = load_dep(gen, "dialect-core")
    manifest_types = load_dep(gen, "manifest-types")
    migration_planner = load_dep(gen, "migration-planner")

    conn = connectors.connect(make_target(gen))
    try:
        dialect = dialect_core.BaseDialect()
        manifest = make_manifest(manifest_types)

        plan1 = make_empty_plan(migration_planner, manifest_types, tmp_path, "plan1.json")
        r1 = deploy_executor.apply(
            plan1, conn, dialect, manifest=manifest, audit_schema="dmt_meta"
        )
        assert field(r1, "status") == "success"

        tables = audit_tables(conn)
        assert "dmt_audit" in tables
        assert "dmt_deploy_lock" in tables

        plan2 = make_empty_plan(migration_planner, manifest_types, tmp_path, "plan2.json")
        r2 = deploy_executor.apply(
            plan2, conn, dialect, manifest=manifest, audit_schema="dmt_meta"
        )
        assert field(r2, "status") == "success"

        tables = audit_tables(conn)
        assert "dmt_audit" in tables
        assert "dmt_deploy_lock" in tables

        id1 = field(r1, "invocation_id")
        id2 = field(r2, "invocation_id")
        assert id1 and id2
        assert id1 != id2

        rows = conn.query("SELECT invocation_id FROM dmt_meta.dmt_audit")
        ids = [r["invocation_id"] for r in rows]
        assert sorted(ids) == sorted([id1, id2])
        assert ids.count(id1) == 1
        assert ids.count(id2) == 1

        lock_rows = conn.query("SELECT COUNT(*) AS n FROM dmt_meta.dmt_deploy_lock")
        assert int(lock_rows[0]["n"]) == 0
    finally:
        conn.close()