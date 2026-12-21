# hotdocs-criterion: sha256:253405ca4b9e48e27f646f8bd693eb6e3f0cd192c32ffebc230be15306da925b
import importlib.util
import json
import os
import sys
import types
from pathlib import Path

import deploy_executor


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_candidates():
    seen = []
    here = Path(deploy_executor.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            seen.append(p)
            break
    env_root = os.environ.get("GEN_ROOT")
    if env_root:
        seen.append(Path(env_root))
    cwd = Path(os.getcwd()).resolve()
    for p in [cwd] + list(cwd.parents):
        if (p / "gen").is_dir():
            seen.append(p / "gen")
    for p in here.parents:
        if (p / "gen").is_dir():
            seen.append(p / "gen")
    out = []
    for s in seen:
        if s not in out:
            out.append(s)
    return out


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def dep(slug, required=True):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    if path is None:
        if required:
            raise AssertionError("dependency not found: " + slug)
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def column(name, type_text, nullable):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def make_target(path):
    kwargs = dict(
        profile_name="shop", target_name="dev", type="duckdb", schema="main",
        database=None, threads=1, credentials={"path": path},
    )
    project_config = None
    try:
        project_config = dep("project-config", required=False)
    except Exception:
        project_config = None
    if project_config is not None and hasattr(project_config, "TargetConfig"):
        return project_config.TargetConfig(**kwargs)
    return types.SimpleNamespace(**kwargs)


def test_ac_exec_005_success_audit_row_and_lock_released(tmp_path):
    manifest_types = dep("manifest-types")
    dialect_core = dep("dialect-core")
    migration_planner = dep("migration-planner")
    connectors = dep("connectors")

    node = {
        "unique_id": "entity.shop.t", "resource_type": "entity", "package": "shop",
        "name": "t", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [column("id", "integer", False), column("label", "string(20)", True)],
        "primary_key": {"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [], "foreign_keys": [], "checks": [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/t.yml",
    }
    manifest_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": node},
    }
    catalog_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    }
    m = manifest_types.manifest_from_dict(manifest_dict)
    catalog = manifest_types.manifest_from_dict(catalog_dict)

    dialect = dialect_core.BaseDialect()
    p = migration_planner.plan(m, catalog, dialect)
    plan_steps = field(p, "steps")
    assert len(plan_steps) >= 1

    target = make_target(str(tmp_path / "dev.duckdb"))
    conn = connectors.connect(target)
    try:
        result = deploy_executor.apply(p, conn, dialect, manifest=m, audit_schema="dmt_meta")
        assert field(result, "status") == "success"

        rows = conn.query(
            "SELECT status, steps_total, steps_succeeded, manifest_json FROM dmt_meta.dmt_audit"
        )
        assert len(rows) == 1
        row = rows[0]
        assert row["status"] == "success"
        assert row["steps_total"] == len(plan_steps)
        assert row["steps_succeeded"] == len(plan_steps)
        assert row["manifest_json"] is not None
        round_tripped = manifest_types.manifest_from_dict(json.loads(row["manifest_json"]))
        assert round_tripped == m

        lock_rows = conn.query("SELECT COUNT(*) AS n FROM dmt_meta.dmt_deploy_lock")
        assert lock_rows[0]["n"] == 0

        created = conn.query("SELECT COUNT(*) AS n FROM core.t")
        assert created[0]["n"] == 0
    finally:
        conn.close()