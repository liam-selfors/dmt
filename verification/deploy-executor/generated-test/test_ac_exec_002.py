# hotdocs-criterion: sha256:216f1bfe7cd9068345a3f6bf52ce7c241f6b0798bdea257c8490e7e9491811b0
import importlib.util
import json
import os
import sys
import types
from pathlib import Path

import deploy_executor


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def find_gen():
    candidates = []
    f = getattr(deploy_executor, "__file__", None)
    if f:
        candidates.extend(Path(f).resolve().parents)
    candidates.extend([Path.cwd().resolve()] + list(Path.cwd().resolve().parents))
    candidates.extend([Path(__file__).resolve().parent] + list(Path(__file__).resolve().parents))
    for p in candidates:
        if p.name == "gen" and p.is_dir():
            return p
    for p in candidates:
        g = p / "gen"
        if g.is_dir() and (g / "deploy-executor").is_dir():
            return g
    for p in candidates:
        g = p / "gen"
        if g.is_dir():
            return g
    raise RuntimeError("no gen directory found")


def dep(slug):
    gen = find_gen()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        ef = getattr(existing, "__file__", None)
        if ef and os.path.realpath(ef) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def make_target():
    kwargs = dict(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )
    try:
        project_config = dep("project-config")
        cls = getattr(project_config, "TargetConfig")
        return cls(**kwargs)
    except Exception:
        return types.SimpleNamespace(**kwargs)


def test_apply_empty_plan_twice_creates_audit_tables_once(tmp_path):
    connectors = dep("connectors")
    dialect_core = dep("dialect-core")
    manifest_types = dep("manifest-types")
    migration_planner = dep("migration-planner")

    metadata = manifest_types.new_metadata()
    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": metadata,
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )

    plan_dict = {
        "metadata": metadata,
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
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan_dict))
    plan = migration_planner.read_plan(str(plan_path))

    dialect = dialect_core.BaseDialect()
    conn = connectors.connect(make_target())
    try:
        r1 = deploy_executor.apply(plan, conn, dialect, manifest=manifest, audit_schema="dmt_meta")
        assert field(r1, "status") == "success"

        rows = conn.query(
            "SELECT table_name FROM information_schema.tables WHERE lower(table_schema) = 'dmt_meta'"
        )
        names = {str(r["table_name"]).lower() for r in rows}
        assert "dmt_audit" in names
        assert "dmt_deploy_lock" in names

        r2 = deploy_executor.apply(plan, conn, dialect, manifest=manifest, audit_schema="dmt_meta")
        assert field(r2, "status") == "success"

        id1 = field(r1, "invocation_id")
        id2 = field(r2, "invocation_id")
        assert id1 and id2
        assert id1 != id2

        audit_rows = conn.query("SELECT invocation_id FROM dmt_meta.dmt_audit")
        ids = [r["invocation_id"] for r in audit_rows]
        assert sorted(ids) == sorted([id1, id2])

        lock_rows = conn.query("SELECT COUNT(*) AS n FROM dmt_meta.dmt_deploy_lock")
        assert int(lock_rows[0]["n"]) == 0
    finally:
        conn.close()