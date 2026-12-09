# hotdocs-criterion: sha256:dd2b84745e366510f7adc77ad75eb1aa8337010df15df20bb3fe30f4ff695692
import importlib.util
import io
import json
import sys
import time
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


def load_dep(slug):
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
    values = dict(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": ":memory:"},
    )
    try:
        project_config = load_dep("project-config")
        cls = getattr(project_config, "TargetConfig")
        return cls(**values)
    except Exception:
        return types.SimpleNamespace(**values)


class Slow:
    def __init__(self, inner):
        object.__setattr__(self, "_inner", inner)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return self._inner.__exit__(*exc)

    def execute(self, sql, params=None):
        if sql.lstrip().startswith("CREATE TABLE core."):
            time.sleep(0.05)
        return self._inner.execute(sql, params)


def _node(name):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "id",
                "type": "integer",
                "nullable": True,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            }
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _step(index, phase, kind, classification, unique_id, relation_key, sql, description):
    return {
        "index": index,
        "phase": phase,
        "kind": kind,
        "classification": classification,
        "unique_id": unique_id,
        "relation_key": relation_key,
        "sql": sql,
        "description": description,
        "reasons": [],
    }


def test_ac_exec_009_transactional_error_rolls_back(tmp_path):
    connectors = load_dep("connectors")
    dialect_core = load_dep("dialect-core")
    migration_planner = load_dep("migration-planner")
    manifest_types = load_dep("manifest-types")
    dmt_logging = load_dep("dmt-logging")

    manifest = manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.a": _node("a"), "entity.shop.b": _node("b")},
    })

    plan_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": [
            _step(1, "create_table", "create_table", "additive", "entity.shop.a",
                  "core.a", "CREATE TABLE core.a (\n  id INTEGER\n)", "create table core.a"),
            _step(2, "create_table", "create_table", "additive", "entity.shop.b",
                  "core.b", "CREATE TABLE core.b (\n  id INTEGER\n)", "create table core.b"),
            _step(3, "metadata", "custom", "safe", "entity.shop.b",
                  "core.b", "SELECT * FROM core.missing_xyz", "select missing"),
        ],
        "summary": {"additive": 2, "safe": 1, "destructive": 0},
        "has_destructive": False,
        "enforcement": {"entity.shop.a": {}, "entity.shop.b": {}},
        "warnings": [],
        "unmanaged": [],
    }
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan_dict), encoding="utf-8")
    plan = migration_planner.read_plan(str(plan_path))

    dialect = dialect_core.BaseDialect()
    assert dialect.capabilities.transactional_ddl is True

    con = connectors.connect(_target_config())
    try:
        con.execute("CREATE SCHEMA IF NOT EXISTS core")
        con.execute("CREATE SCHEMA IF NOT EXISTS dmt_meta")
        slow = Slow(con)

        buf = io.StringIO()
        dmt_logging.reset()
        dmt_logging.configure(fmt="json", level="debug", stream=buf)
        try:
            result = deploy_executor.apply(
                plan, slow, dialect, manifest=manifest, audit_schema="dmt_meta"
            )
        finally:
            dmt_logging.reset()

        assert field(result, "status") == "error"
        steps = field(result, "steps")
        assert len(steps) == 3
        by_index = {field(s, "index"): s for s in steps}
        for i in (1, 2):
            d = field(by_index[i], "duration_ms")
            assert 40 <= d <= 5000, (i, d)
        assert field(by_index[3], "status") == "error"

        records = []
        for line in buf.getvalue().splitlines():
            line = line.strip()
            if not line:
                continue
            records.append(json.loads(line))
        errors = [r for r in records if r.get("event") == "apply.step.error"]
        assert len(errors) == 1, errors
        rec = errors[0]
        idx = rec["index"] if "index" in rec else rec.get("step")
        assert idx == 3
        assert rec["msg"].startswith("step 3 ")
        assert "failed: " in rec["msg"]

        inv = field(result, "invocation_id")
        rows = con.query(
            "SELECT status, steps_total, steps_succeeded FROM dmt_meta.dmt_audit "
            "WHERE invocation_id = ?",
            [inv],
        )
        assert len(rows) == 1
        row = rows[0]
        assert row["status"] == "error"
        assert row["steps_total"] == 3
        assert row["steps_succeeded"] == 0
    finally:
        con.close()


def test_ac_exec_009_audit_nodes_nullability():
    nodes = deploy_executor.audit_nodes("dmt_meta")
    by_name = {field(n, "name"): n for n in nodes}
    assert set(by_name) == {"dmt_audit", "dmt_deploy_lock"}

    not_null = {
        "dmt_audit": {"invocation_id"},
        "dmt_deploy_lock": {"lock_name", "invocation_id", "acquired_at"},
    }
    for table, required in not_null.items():
        cols = field(by_name[table], "columns")
        names = [field(c, "name") for c in cols]
        for name in required:
            assert name in names, (table, name)
        for c in cols:
            name = field(c, "name")
            expected = name not in required
            assert field(c, "nullable") is expected, (table, name)