# hotdocs-criterion: sha256:8da566feeec3a44ddb6255c35e238c2746907c1c29be7701d2062063f07cc3f2
import importlib.util
import json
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


def _gen_dir():
    return next(p for p in Path(deploy_executor.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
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


def _target_config():
    values = {
        "profile_name": "shop",
        "target_name": "dev",
        "type": "duckdb",
        "schema": "main",
        "database": None,
        "threads": 1,
        "credentials": {"path": ":memory:"},
    }
    try:
        project_config = _load_dep("project-config")
        cls = getattr(project_config, "TargetConfig", None)
        if cls is not None:
            return cls(**values)
    except Exception:
        pass
    return types.SimpleNamespace(**values)


def _table_names(conn, schema):
    rows = conn.query(
        "SELECT table_name FROM information_schema.tables "
        "WHERE lower(table_schema) = ?",
        [schema.lower()],
    )
    return {str(r["table_name"]).lower() for r in rows}


def test_ac_exec_002_audit_tables_created_once_and_runs_recorded(tmp_path):
    connectors = _load_dep("connectors")
    dialect_core = _load_dep("dialect-core")
    manifest_types = _load_dep("manifest-types")
    migration_planner = _load_dep("migration-planner")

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
    plan_path.write_text(json.dumps(plan_dict), encoding="utf-8")
    empty_plan = migration_planner.read_plan(str(plan_path))
    assert list(field(empty_plan, "steps")) == []

    dialect = dialect_core.BaseDialect()
    conn = connectors.connect(_target_config())
    try:
        first = deploy_executor.apply(
            empty_plan, conn, dialect, manifest=manifest, audit_schema="dmt_meta"
        )

        names = _table_names(conn, "dmt_meta")
        assert "dmt_audit" in names
        assert "dmt_deploy_lock" in names

        # Second run must not try to create the audit tables again (no error).
        second = deploy_executor.apply(
            empty_plan, conn, dialect, manifest=manifest, audit_schema="dmt_meta"
        )

        names_after = _table_names(conn, "dmt_meta")
        assert "dmt_audit" in names_after
        assert "dmt_deploy_lock" in names_after

        id1 = field(first, "invocation_id")
        id2 = field(second, "invocation_id")
        assert id1
        assert id2
        assert id1 != id2

        for inv in (id1, id2):
            rows = conn.query(
                "SELECT COUNT(*) AS n FROM dmt_meta.dmt_audit WHERE invocation_id = ?",
                [inv],
            )
            assert int(rows[0]["n"]) == 1, inv

        lock_rows = conn.query("SELECT COUNT(*) AS n FROM dmt_meta.dmt_deploy_lock")
        assert int(lock_rows[0]["n"]) == 0
    finally:
        conn.close()