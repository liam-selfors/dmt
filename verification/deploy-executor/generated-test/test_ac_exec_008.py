# hotdocs-criterion: sha256:e8134c6eab5d77e6933b12dda6e16127a85d06e1879e7aa60d4b9dd12a69932f
"""AC-EXEC-008: apply logs apply.step.start / apply.step.done through dmt-logging,
one done event per migration-planner group_steps change."""

import importlib.util
import inspect
import io
import json
import sys
from pathlib import Path

import pytest

import deploy_executor


SLUGS = ("dmt-logging", "manifest-types", "migration-planner", "dialect-core")


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dep_path(gen, slug):
    name = slug.replace("-", "_")
    base = Path(gen) / slug
    flat = base / (name + ".py")
    if flat.is_file():
        return flat
    pkg = base / name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _is_gen(p):
    try:
        return p.is_dir() and all(_dep_path(p, s) is not None for s in SLUGS)
    except Exception:
        return False


def _gen_from_file(f):
    try:
        path = Path(f).resolve()
    except Exception:
        return None
    for p in [path] + list(path.parents):
        if p.name == "gen" and _is_gen(p):
            return p
    # <gen>/<slug>/<module>.py or <gen>/<slug>/<module>/__init__.py
    for p in list(path.parents)[:4]:
        if _is_gen(p):
            return p
    return None


def _find_gen():
    # 1. The module under test's own location.
    f = getattr(deploy_executor, "__file__", None)
    if f:
        g = _gen_from_file(f)
        if g is not None:
            return g
    # 2. Dependencies already loaded (and registered) by deploy_executor.
    for slug in SLUGS:
        mod = sys.modules.get(slug.replace("-", "_"))
        mf = getattr(mod, "__file__", None) if mod is not None else None
        if mf:
            g = _gen_from_file(mf)
            if g is not None:
                return g
    # 3. Let deploy_executor load manifest-types itself, then find its file.
    try:
        nodes = deploy_executor.audit_nodes("dmt_meta")
        for n in nodes or []:
            if isinstance(n, dict):
                continue
            try:
                g = _gen_from_file(inspect.getfile(type(n)))
            except Exception:
                g = None
            if g is not None:
                return g
    except Exception:
        pass
    for slug in SLUGS:
        mod = sys.modules.get(slug.replace("-", "_"))
        mf = getattr(mod, "__file__", None) if mod is not None else None
        if mf:
            g = _gen_from_file(mf)
            if g is not None:
                return g
    # 4. Search near sys.path entries, the working directory and this file.
    starts = []
    for entry in list(sys.path):
        if entry:
            starts.append(entry)
    starts.append(str(Path.cwd()))
    starts.append(__file__)
    seen = set()
    for s in starts:
        try:
            start = Path(s).resolve()
        except Exception:
            continue
        for p in [start] + list(start.parents):
            if p in seen:
                continue
            seen.add(p)
            if p.name == "gen" and _is_gen(p):
                return p
            cand = p / "gen"
            if _is_gen(cand):
                return cand
    return None


def _dep(gen, slug):
    name = slug.replace("-", "_")
    path = _dep_path(gen, slug)
    assert path is not None, "dependency " + slug + " not found under " + str(gen)
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), name)


class Deps:
    pass


@pytest.fixture
def deps():
    gen = _find_gen()
    assert gen is not None, "could not locate the gen directory"
    d = Deps()
    d.gen = gen
    d.tool_root = str(Path(gen).parent)
    d.dmt_logging = _dep(gen, "dmt-logging")
    d.manifest_types = _dep(gen, "manifest-types")
    d.migration_planner = _dep(gen, "migration-planner")
    d.dialect_core = _dep(gen, "dialect-core")
    d.dmt_logging.reset()
    yield d
    d.dmt_logging.reset()


class DuckConnection:
    """A connection following the connectors Connection interface, over DuckDB."""

    adapter_type = "duckdb"

    def __init__(self):
        duckdb = pytest.importorskip("duckdb")
        self.raw = duckdb.connect(database=":memory:", read_only=False)

    def execute(self, sql, params=None):
        if params is None:
            self.raw.execute(sql)
        else:
            self.raw.execute(sql, params)
        return None

    def query(self, sql, params=None):
        if params is None:
            self.raw.execute(sql)
        else:
            self.raw.execute(sql, params)
        desc = self.raw.description or []
        cols = [c[0].lower() for c in desc]
        rows = self.raw.fetchall() if desc else []
        return [dict(zip(cols, r)) for r in rows]

    def begin(self):
        self.raw.begin()

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def make_manifest(deps):
    column = {
        "name": "id", "type": "integer", "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }
    node = {
        "unique_id": "entity.shop.customer", "resource_type": "entity", "package": "shop",
        "name": "customer", "database": None, "schema": "core", "source_name": None,
        "description": "customers", "subject_area": None, "tags": [], "owner": None,
        "meta": {}, "columns": [column], "primary_key": None, "unique_keys": [],
        "foreign_keys": [], "checks": [], "indexes": [], "physical": {}, "grants": [],
        "renamed_from": None, "original_file_path": "models/customer.yml",
    }
    d = {
        "metadata": deps.manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": node},
    }
    return deps.manifest_types.manifest_from_dict(d)


def make_step(index, phase, kind, unique_id, relation_key, sql, description):
    return {
        "index": index, "phase": phase, "kind": kind, "classification": "additive",
        "unique_id": unique_id, "relation_key": relation_key, "sql": sql,
        "description": description,
        "reasons": [] if kind == "create_schema" else [{
            "kind": kind, "column": None, "constraint": None, "constraint_kind": None,
            "detail": {}, "message": description,
        }],
    }


def make_plan(deps, tmp_path, steps, filename):
    d = {
        "metadata": deps.manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "steps": steps,
        "summary": {"additive": 2, "safe": 0, "destructive": 0},
        "has_destructive": False,
        "enforcement": {"entity.shop.customer": {}},
        "warnings": [], "unmanaged": [],
    }
    path = tmp_path / filename
    path.write_text(json.dumps(d), encoding="utf-8")
    return deps.migration_planner.read_plan(str(path))


def schema_step(index):
    return make_step(index, "create_schema", "create_schema", None, "core",
                     "CREATE SCHEMA IF NOT EXISTS core", "create schema core")


def table_step(index):
    return make_step(index, "create_table", "create_table", "entity.shop.customer",
                     "core.customer", "CREATE TABLE core.customer (\n  id INTEGER\n)",
                     "create table core.customer")


def comment_step(index):
    return make_step(index, "create_table", "create_table", "entity.shop.customer",
                     "core.customer", "COMMENT ON TABLE core.customer IS 'customers'",
                     "create table core.customer")


def run_apply(deps, plan):
    conn = DuckConnection()
    try:
        result = deploy_executor.apply(
            plan, conn, deps.dialect_core.BaseDialect(),
            manifest=make_manifest(deps), audit_schema="dmt_meta",
            repo_root=deps.tool_root,
        )
    finally:
        conn.close()
    assert field(result, "status") == "success", result
    return result


def records(buf):
    out = []
    for line in buf.getvalue().splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def step_events(buf):
    return [r for r in records(buf) if r.get("event") in ("apply.step.start", "apply.step.done")]


def test_two_changes_start_and_done_events_then_info_level(deps, tmp_path):
    plan = make_plan(deps, tmp_path, [schema_step(1), table_step(2)], "plan1.json")
    buf = io.StringIO()
    deps.dmt_logging.configure(fmt="json", level="debug", stream=buf)
    run_apply(deps, plan)

    events = step_events(buf)
    kinds = {1: "create_schema", 2: "create_table"}
    descriptions = {1: "create schema core", 2: "create table core.customer"}
    positions = {}
    for idx in (1, 2):
        starts = [(i, e) for i, e in enumerate(events)
                  if e["event"] == "apply.step.start" and e.get("index") == idx]
        dones = [(i, e) for i, e in enumerate(events)
                 if e["event"] == "apply.step.done" and e.get("index") == idx]
        assert len(starts) == 1, events
        assert len(dones) == 1, events
        s_pos, s = starts[0]
        d_pos, d = dones[0]
        assert s["level"] == "debug"
        assert s["kind"] == kinds[idx]
        assert d["level"] == "info"
        assert d["kind"] == kinds[idx]
        assert d["msg"] == descriptions[idx]
        assert d["label"] == "[" + str(idx) + "]"
        assert s_pos < d_pos
        positions[idx] = (s_pos, d_pos)
    assert positions[1][0] < positions[2][0]
    assert positions[1][1] < positions[2][1]

    # Second apply, at level info, on a fresh target.
    deps.dmt_logging.reset()
    buf2 = io.StringIO()
    deps.dmt_logging.configure(fmt="json", level="info", stream=buf2)
    plan2 = make_plan(deps, tmp_path, [schema_step(1), table_step(2)], "plan2.json")
    run_apply(deps, plan2)

    apply_events = [r for r in records(buf2) if str(r.get("event", "")).startswith("apply.")]
    assert len(apply_events) == 2, apply_events
    assert all(e["event"] == "apply.step.done" for e in apply_events)
    assert [e["index"] for e in apply_events] == [1, 2]


def test_one_change_rendered_as_two_statements_reported_once(deps, tmp_path):
    plan = make_plan(deps, tmp_path, [schema_step(1), table_step(2), comment_step(3)], "plan.json")
    buf = io.StringIO()
    deps.dmt_logging.configure(fmt="json", level="debug", stream=buf)
    run_apply(deps, plan)

    events = step_events(buf)
    starts = [(i, e) for i, e in enumerate(events) if e["event"] == "apply.step.start"]
    dones = [(i, e) for i, e in enumerate(events) if e["event"] == "apply.step.done"]

    assert [e["index"] for _, e in starts] == [1, 2, 3], events
    for _, e in starts:
        assert e["level"] == "debug"
    assert len(dones) == 2, events

    _, d1 = dones[0]
    assert d1["level"] == "info"
    assert d1["index"] == 1
    assert d1["last"] == 1
    assert d1["label"] == "[1]"
    assert d1["msg"] == "create schema core"
    assert d1["kind"] == "create_schema"

    d2_pos, d2 = dones[1]
    assert d2["level"] == "info"
    assert d2["index"] == 2
    assert d2["last"] == 3
    assert d2["label"] == "[2-3]"
    assert d2["msg"] == "create table core.customer"
    assert d2["kind"] == "create_table"

    start3_pos = next(i for i, e in starts if e["index"] == 3)
    assert d2_pos > start3_pos