# hotdocs-criterion: sha256:a28ceb8d8f8f9454d7f6322cd57f472e0b62e5a5fb7f6278edc95f16f6e9260f
import importlib.util
import json
import sys
from pathlib import Path

import pytest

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
    resolved = str(path.resolve())
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if str(Path(existing.__file__).resolve()) == resolved:
            return existing
    return load_module(str(path), module_name)


class RecordingConnection:
    adapter_type = "duckdb"

    def __init__(self):
        self.statements = []
        self.calls = []

    def execute(self, sql, params=None):
        self.statements.append(sql)
        self.calls.append(("execute", sql))
        return None

    def query(self, sql, params=None):
        self.statements.append(sql)
        self.calls.append(("query", sql))
        return []

    def begin(self):
        self.calls.append(("begin", None))

    def commit(self):
        self.calls.append(("commit", None))

    def rollback(self):
        self.calls.append(("rollback", None))

    def close(self):
        self.calls.append(("close", None))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "00000000-0000-0000-0000-000000000001",
    }


def _build_plan(tmp_path):
    migration_planner = _load_dep("migration-planner")
    plan_dict = {
        "metadata": _metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": [
            {
                "index": 1,
                "phase": "create_table",
                "kind": "create_table",
                "classification": "additive",
                "unique_id": "entity.shop.new_table",
                "relation_key": "core.new_table",
                "sql": "CREATE TABLE core.new_table (\n  id INTEGER\n)",
                "description": "create table core.new_table",
            },
            {
                "index": 2,
                "phase": "drop",
                "kind": "drop_table",
                "classification": "destructive",
                "unique_id": "table.core.old",
                "relation_key": "core.old",
                "sql": "DROP TABLE core.old",
                "description": "drop table core.old",
            },
        ],
        "summary": {"additive": 1, "safe": 0, "destructive": 1},
        "has_destructive": True,
        "enforcement": {"entity.shop.new_table": {}},
        "warnings": [],
        "unmanaged": [],
    }
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan_dict), encoding="utf-8")
    plan = migration_planner.read_plan(str(plan_path))
    assert field(plan, "has_destructive") is True
    return plan


def _build_manifest():
    manifest_types = _load_dep("manifest-types")
    return manifest_types.manifest_from_dict(
        {
            "metadata": _metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )


def _build_dialect():
    dialect_core = _load_dep("dialect-core")
    return dialect_core.BaseDialect()


def test_destructive_plan_refused_without_allow_destructive(tmp_path):
    plan = _build_plan(tmp_path)
    manifest = _build_manifest()
    dialect = _build_dialect()
    connection = RecordingConnection()

    with pytest.raises(deploy_executor.PolicyRefused) as excinfo:
        deploy_executor.apply(
            plan,
            connection,
            dialect,
            manifest=manifest,
            audit_schema="dmt_meta",
        )

    assert "[2] drop table core.old" in str(excinfo.value)
    assert connection.statements == []
    assert not any(kind in ("execute", "query", "begin", "commit") for kind, _ in connection.calls)