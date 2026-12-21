# hotdocs-criterion: sha256:f615772efdb695d99a8a8ab7c30fbe7ede0bc63a4528060651369835bad3ecfc
import importlib.util
import inspect
import io
import json
import os
import sys
import time
import types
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


_SIGNATURES = {
    "dmt-logging": ("configure", "log", "register_secret", "redact", "reset", "invocation_id"),
    "connectors": ("connect", "driver_for", "Connection", "QueryError"),
    "dialect-core": ("BaseDialect", "resolve_enforcement", "sql_string"),
    "migration-planner": ("read_plan", "group_steps", "plan_to_dict"),
    "manifest-types": ("manifest_from_dict", "new_metadata", "manifest_to_dict"),
    "project-config": ("TargetConfig",),
}


def _has_signature(mod, slug):
    names = _SIGNATURES.get(slug, ())
    if not names:
        return False
    try:
        return all(hasattr(mod, n) for n in names)
    except Exception:
        return False


def _start_paths():
    starts = []
    try:
        starts.append(Path(inspect.getfile(deploy_executor.apply)).resolve())
    except Exception:
        pass
    f = getattr(deploy_executor, "__file__", None)
    if f:
        starts.append(Path(f).resolve())
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    return starts


def _ancestors():
    seen = []
    for s in _start_paths():
        for p in [s] + list(s.parents):
            if p not in seen:
                seen.append(p)
    return seen


def _module_file_in(base, module_name):
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _from_executor_globals(slug):
    for value in list(vars(deploy_executor).values()):
        if isinstance(value, types.ModuleType) and _has_signature(value, slug):
            return value
    return None


def _from_sys_modules(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and _has_signature(existing, slug):
        return existing
    for mod in list(sys.modules.values()):
        if not isinstance(mod, types.ModuleType):
            continue
        mf = getattr(mod, "__file__", None) or ""
        if module_name in mf and _has_signature(mod, slug):
            return mod
    return None


def _from_filesystem(slug):
    module_name = slug.replace("-", "_")
    for p in _ancestors():
        for base in (p / "gen" / slug, p / slug if p.name == "gen" else None):
            if base is None:
                continue
            try:
                path = _module_file_in(base, module_name)
            except OSError:
                path = None
            if path is not None:
                return load_module(str(path), module_name)
    # bounded walk below the closest few ancestors
    for p in _ancestors()[:6]:
        try:
            base_depth = len(p.parts)
            for root, dirs, files in os.walk(str(p)):
                rp = Path(root)
                if len(rp.parts) - base_depth >= 4:
                    dirs[:] = []
                dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
                if rp.name == slug:
                    path = _module_file_in(rp, module_name)
                    if path is not None:
                        return load_module(str(path), module_name)
        except OSError:
            continue
    return None


def _dep(slug):
    for finder in (_from_executor_globals, _from_sys_modules, _from_filesystem):
        try:
            mod = finder(slug)
        except Exception:
            mod = None
        if mod is not None:
            return mod
    return None


def _require(slug):
    mod = _dep(slug)
    if mod is None:
        try:
            deploy_executor.audit_nodes("dmt_meta")
        except Exception:
            pass
        mod = _dep(slug)
    if mod is None:
        pytest.fail("could not locate dependency " + slug)
    return mod


class Slow:
    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def execute(self, sql, params=None):
        if sql.startswith("CREATE TABLE core."):
            time.sleep(0.05)
        return self._inner.execute(sql, params)


def _target_config():
    values = dict(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )
    project_config = _dep("project-config")
    if project_config is not None and hasattr(project_config, "TargetConfig"):
        try:
            return project_config.TargetConfig(**values)
        except Exception:
            pass
    return types.SimpleNamespace(**values)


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


def _step(index, phase, kind, unique_id, relation_key, sql, description):
    return {
        "index": index,
        "phase": phase,
        "kind": kind,
        "classification": "additive",
        "unique_id": unique_id,
        "relation_key": relation_key,
        "sql": sql,
        "description": description,
        "reasons": [],
    }


@pytest.fixture
def logging_mod():
    mod = _require("dmt-logging")
    mod.reset()
    yield mod
    mod.reset()


def test_ac_exec_009_transactional_error_rolls_back(tmp_path, logging_mod):
    connectors = _require("connectors")
    dialect_core = _require("dialect-core")
    planner = _require("migration-planner")
    manifest_types = _require("manifest-types")

    buf = io.StringIO()
    logging_mod.configure(fmt="json", level="debug", stream=buf)

    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.shop.a": _node("a"), "entity.shop.b": _node("b")},
        }
    )

    plan_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": [
            _step(1, "create_table", "create_table", "entity.shop.a", "core.a",
                  "CREATE TABLE core.a (\n  id INTEGER\n)", "create table core.a"),
            _step(2, "create_table", "create_table", "entity.shop.b", "core.b",
                  "CREATE TABLE core.b (\n  id INTEGER\n)", "create table core.b"),
            _step(3, "metadata", "comment_table", "entity.shop.b", "core.b",
                  "SELECT * FROM core.missing_xyz", "query missing table"),
        ],
        "summary": {"additive": 3, "safe": 0, "destructive": 0},
        "has_destructive": False,
        "enforcement": {"entity.shop.a": {}, "entity.shop.b": {}},
        "warnings": [],
        "unmanaged": [],
    }
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan_dict), encoding="utf-8")
    plan = planner.read_plan(str(plan_path))

    con = connectors.connect(_target_config())
    try:
        con.execute("CREATE SCHEMA IF NOT EXISTS core")
        slow = Slow(con)
        dialect = dialect_core.BaseDialect()
        assert dialect.capabilities.transactional_ddl is True

        result = deploy_executor.apply(
            plan, slow, dialect, manifest=manifest, audit_schema="dmt_meta"
        )

        assert field(result, "status") == "error"
        steps = sorted(field(result, "steps"), key=lambda s: field(s, "index"))
        assert len(steps) == 3
        for s in steps[:2]:
            d = field(s, "duration_ms")
            assert 40 <= d <= 5000, d
        assert field(steps[2], "status") == "error"

        records = []
        for line in buf.getvalue().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except ValueError:
                continue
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
        assert rows[0]["status"] == "error"
        assert rows[0]["steps_total"] == 3
        assert rows[0]["steps_succeeded"] == 0
    finally:
        try:
            con.close()
        except Exception:
            pass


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
        for r in required:
            assert r in names, (table, r)
        for c in cols:
            name = field(c, "name")
            expected = name not in required
            assert field(c, "nullable") is expected, (table, name)