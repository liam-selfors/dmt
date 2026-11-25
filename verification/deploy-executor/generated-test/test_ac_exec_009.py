# hotdocs-criterion: sha256:8a0c7fad33bd60bb0ca00cb6a5c7560591569dfdb9a141afe97450c4a046562f
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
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


def dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


class Slow:
    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def execute(self, sql, params=None):
        if sql.startswith("CREATE TABLE core."):
            time.sleep(0.05)
        return self._inner.execute(sql, params)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._inner.close()
        return False


def _column(name):
    return {"name": name, "type": "integer", "nullable": True, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def _node(name):
    return {"unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
            "name": name, "database": None, "schema": "core", "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
            "columns": [_column("id")], "primary_key": None, "unique_keys": [],
            "foreign_keys": [], "checks": [], "indexes": [], "physical": {}, "grants": [],
            "renamed_from": None, "original_file_path": "models/" + name + ".yml"}


def _connect():
    connectors = dep("connectors")
    project_config = dep("project-config")
    target = project_config.TargetConfig(
        profile_name="shop", target_name="dev", type="duckdb", schema="main",
        database=None, threads=1, credentials={"path": ":memory:"})
    return connectors.connect(target)


def test_transactional_error_rolls_back_and_logs():
    manifest_types = dep("manifest-types")
    migration_planner = dep("migration-planner")
    dialect_core = dep("dialect-core")
    dmt_logging = dep("dmt-logging")

    con = _connect()
    try:
        con.execute("CREATE SCHEMA IF NOT EXISTS core")
        con.execute("CREATE SCHEMA IF NOT EXISTS dmt_meta")
        slow = Slow(con)

        manifest = manifest_types.manifest_from_dict({
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.shop.a": _node("a"), "entity.shop.b": _node("b")},
        })

        plan_dict = {
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
            "steps": [
                {"index": 1, "phase": "create_table", "kind": "create_table",
                 "classification": "additive", "unique_id": "entity.shop.a",
                 "relation_key": "core.a", "sql": "CREATE TABLE core.a (\n  id INTEGER\n)",
                 "description": "create table core.a"},
                {"index": 2, "phase": "create_table", "kind": "create_table",
                 "classification": "additive", "unique_id": "entity.shop.b",
                 "relation_key": "core.b", "sql": "CREATE TABLE core.b (\n  id INTEGER\n)",
                 "description": "create table core.b"},
                {"index": 3, "phase": "metadata", "kind": "comment",
                 "classification": "safe", "unique_id": "entity.shop.b",
                 "relation_key": "core.b", "sql": "SELECT * FROM core.missing_xyz",
                 "description": "failing step"},
            ],
            "summary": {"additive": 2, "safe": 1, "destructive": 0},
            "has_destructive": False,
            "enforcement": {"entity.shop.a": {}, "entity.shop.b": {}},
            "warnings": [], "unmanaged": [],
        }
        tmp = tempfile.mkdtemp()
        plan_path = os.path.join(tmp, "plan.json")
        with open(plan_path, "w", encoding="utf-8") as fh:
            json.dump(plan_dict, fh)
        plan = migration_planner.read_plan(plan_path)

        dialect = dialect_core.BaseDialect()
        assert field(field(dialect, "capabilities"), "transactional_ddl") is True

        buf = io.StringIO()
        dmt_logging.reset()
        dmt_logging.configure(fmt="json", stream=buf, level="debug")
        try:
            result = deploy_executor.apply(plan, slow, dialect, manifest=manifest,
                                           audit_schema="dmt_meta")
        finally:
            dmt_logging.reset()

        assert field(result, "status") == "error"
        steps = {field(s, "index"): s for s in field(result, "steps")}
        for i in (1, 2):
            d = field(steps[i], "duration_ms")
            assert 40 <= d <= 5000, (i, d)
        assert field(steps[3], "status") == "error"

        events = []
        for line in buf.getvalue().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
        errs = [e for e in events if e.get("event") == "apply.step.error"]
        assert len(errs) == 1, errs
        ev = errs[0]
        idx = ev["index"] if "index" in ev else ev.get("step")
        assert idx == 3
        assert ev["msg"].startswith("step 3 ")
        assert "failed: " in ev["msg"]

        rows = con.query(
            "SELECT status, steps_total, steps_succeeded FROM dmt_meta.dmt_audit "
            "WHERE invocation_id = ?", [field(result, "invocation_id")])
        assert len(rows) == 1
        assert rows[0]["status"] == "error"
        assert rows[0]["steps_total"] == 3
        assert rows[0]["steps_succeeded"] == 0
    finally:
        con.close()


def test_audit_nodes_nullability():
    nodes = deploy_executor.audit_nodes("dmt_meta")
    by_name = {field(n, "name"): n for n in nodes}
    assert set(by_name) == {"dmt_audit", "dmt_deploy_lock"}
    not_null = {"dmt_audit": {"invocation_id"},
                "dmt_deploy_lock": {"lock_name", "invocation_id", "acquired_at"}}
    for name, node in by_name.items():
        cols = field(node, "columns")
        assert cols
        for c in cols:
            cname = field(c, "name")
            expected = cname not in not_null[name]
            assert field(c, "nullable") is expected, (name, cname)
        names = {field(c, "name") for c in cols}
        assert not_null[name] <= names