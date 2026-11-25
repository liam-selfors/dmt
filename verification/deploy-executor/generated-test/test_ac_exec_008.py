# hotdocs-criterion: sha256:5aab92c92ebd9fac04e935bc19a77be246e8649562b13a0483ac1c4b1072ea8b
import importlib.util
import io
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
    candidates = []
    try:
        candidates.append(Path(deploy_executor.__file__).resolve())
    except Exception:
        pass
    candidates.append(Path(__file__).resolve())
    candidates.append(Path.cwd().resolve() / "x")
    for start in candidates:
        for p in start.parents:
            if p.name == "gen" and p.is_dir():
                return p
            if (p / "gen").is_dir():
                return p / "gen"
    raise RuntimeError("cannot locate gen directory")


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


def make_node(name):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "main",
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


def build_inputs(tmp_path):
    manifest_types = dep("manifest-types")
    migration_planner = dep("migration-planner")
    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {
                "entity.shop.t_one": make_node("t_one"),
                "entity.shop.t_two": make_node("t_two"),
            },
        }
    )
    steps = []
    for i, name in ((1, "t_one"), (2, "t_two")):
        steps.append(
            {
                "index": i,
                "phase": "create_table",
                "kind": "create_table",
                "classification": "additive",
                "unique_id": "entity.shop." + name,
                "relation_key": "main." + name,
                "sql": "CREATE TABLE main." + name + " (\n  id INTEGER\n)",
                "description": "create table main." + name,
            }
        )
    plan_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": steps,
        "summary": {"additive": 2, "safe": 0, "destructive": 0},
        "has_destructive": False,
        "enforcement": {"entity.shop.t_one": {}, "entity.shop.t_two": {}},
        "warnings": [],
        "unmanaged": [],
    }
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan_dict))
    plan = migration_planner.read_plan(str(plan_path))
    return manifest, plan


def make_connection():
    connectors = dep("connectors")
    values = {
        "profile_name": "shop",
        "target_name": "dev",
        "type": "duckdb",
        "schema": "main",
        "database": None,
        "threads": 1,
        "credentials": {"path": ":memory:"},
    }
    target = None
    try:
        project_config = dep("project-config")
        target = project_config.TargetConfig(**values)
    except Exception:
        target = types.SimpleNamespace(**values)
    return connectors.connect(target)


def make_dialect():
    dialect_core = dep("dialect-core")
    return dialect_core.BaseDialect()


def parse(buf):
    out = []
    for line in buf.getvalue().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def run_apply(plan, manifest):
    conn = make_connection()
    try:
        return deploy_executor.apply(
            plan, conn, make_dialect(), manifest=manifest, audit_schema="main"
        )
    finally:
        try:
            conn.close()
        except Exception:
            pass


def test_ac_exec_008(tmp_path):
    dmt_logging = dep("dmt-logging")
    manifest, plan = build_inputs(tmp_path)
    descriptions = {1: "create table main.t_one", 2: "create table main.t_two"}

    try:
        # Debug level: start + done per step
        dmt_logging.reset()
        buf = io.StringIO()
        dmt_logging.configure(fmt="json", level="debug", stream=buf)
        result = run_apply(plan, manifest)
        assert field(result, "status") == "success"

        records = [
            r for r in parse(buf) if str(r.get("event", "")).startswith("apply.step.")
        ]
        seq = [(r.get("level"), r.get("event"), r.get("index")) for r in records]
        assert seq == [
            ("debug", "apply.step.start", 1),
            ("info", "apply.step.done", 1),
            ("debug", "apply.step.start", 2),
            ("info", "apply.step.done", 2),
        ]
        for r in records:
            assert r.get("kind") == "create_table"
        for r in records:
            if r["event"] == "apply.step.done":
                assert r["msg"] == descriptions[r["index"]]

        # Info level on a fresh target: exactly two apply step events, both done
        dmt_logging.reset()
        buf2 = io.StringIO()
        dmt_logging.configure(fmt="json", level="info", stream=buf2)
        result2 = run_apply(plan, manifest)
        assert field(result2, "status") == "success"

        apply_records = [
            r for r in parse(buf2) if str(r.get("event", "")).startswith("apply.step.")
        ]
        assert len(apply_records) == 2
        assert all(r["event"] == "apply.step.done" for r in apply_records)
        assert all(r["level"] == "info" for r in apply_records)
        assert [r.get("index") for r in apply_records] == [1, 2]
    finally:
        dmt_logging.reset()