# hotdocs-criterion: sha256:e9798f9b60276db96a1ea7fe71b48a5fc9ef5f2b37b72884494dabd42066b88b
import dataclasses
import importlib.util
import json
import sys
from pathlib import Path

import pytest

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
    candidates = []
    try:
        candidates.extend(Path(deploy_executor.__file__).resolve().parents)
    except Exception:
        pass
    cwd = Path.cwd().resolve()
    candidates.append(cwd / "gen")
    candidates.extend(p / "gen" for p in [cwd] + list(cwd.parents))
    for p in candidates:
        if p.name == "gen" and p.is_dir():
            return p
    return None


def dep_path(slug):
    gen = find_gen()
    if gen is None:
        return None
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def load_dep(slug):
    module_name = slug.replace("-", "_")
    path = dep_path(slug)
    if path is None:
        pytest.skip("dependency " + slug + " not found")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


class _Target:
    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


@pytest.fixture
def deps():
    manifest_types = load_dep("manifest-types")
    dialect_core = load_dep("dialect-core")
    migration_planner = load_dep("migration-planner")
    connectors = load_dep("connectors")
    project_config = None
    if dep_path("project-config") is not None:
        try:
            project_config = load_dep("project-config")
        except Exception:
            project_config = None
    return {
        "manifest_types": manifest_types,
        "dialect_core": dialect_core,
        "migration_planner": migration_planner,
        "connectors": connectors,
        "project_config": project_config,
    }


def make_connection(deps, tmp_path, name):
    kwargs = dict(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": str(tmp_path / (name + ".duckdb"))},
    )
    pc = deps["project_config"]
    if pc is not None and hasattr(pc, "TargetConfig"):
        target = pc.TargetConfig(**kwargs)
    else:
        target = _Target(**kwargs)
    return deps["connectors"].connect(target)


def make_manifest(deps):
    mt = deps["manifest_types"]
    return mt.manifest_from_dict(
        {
            "metadata": mt.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )


def make_plan(deps, tmp_path, name):
    mt = deps["manifest_types"]
    sqls = [
        "CREATE TABLE main.t1 (id INTEGER)",
        "CREATE TABL main.t2 (id INTEGER)",
        "CREATE TABLE main.t3 (id INTEGER)",
    ]
    steps = []
    for i, sql in enumerate(sqls, start=1):
        steps.append(
            {
                "index": i,
                "phase": "create_table",
                "kind": "create_table",
                "classification": "additive",
                "unique_id": "entity.shop.t" + str(i),
                "relation_key": "main.t" + str(i),
                "sql": sql,
                "description": "create table main.t" + str(i),
            }
        )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": steps,
        "summary": {"additive": 3, "safe": 0, "destructive": 0},
        "has_destructive": False,
        "enforcement": {},
        "warnings": [],
        "unmanaged": [],
    }
    out_dir = tmp_path / (name + "_plan")
    out_dir.mkdir()
    path = out_dir / "plan.json"
    path.write_text(json.dumps(d), encoding="utf-8")
    return deps["migration_planner"].read_plan(str(path))


def table_exists(conn, name):
    rows = conn.query(
        "SELECT table_name FROM information_schema.tables WHERE lower(table_name) = ?",
        [name],
    )
    return len(rows) > 0


def non_transactional_dialect(dialect_core):
    base_caps = dialect_core.BaseDialect().capabilities
    caps = dataclasses.replace(base_caps, transactional_ddl=False)

    class AssignedDialect(dialect_core.BaseDialect):
        def __init__(self, **kw):
            super().__init__(**kw)
            self.capabilities = caps

    try:
        d = AssignedDialect()
        if field(d.capabilities, "transactional_ddl") is False:
            return d
    except AttributeError:
        pass

    class PropertyDialect(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return caps

        @capabilities.setter
        def capabilities(self, value):
            pass

    return PropertyDialect()


def statuses(result):
    steps = sorted(field(result, "steps"), key=lambda s: field(s, "index"))
    return [field(s, "status") for s in steps]


def test_transactional_rollback(deps, tmp_path):
    conn = make_connection(deps, tmp_path, "tx")
    try:
        dialect = deps["dialect_core"].BaseDialect()
        assert field(dialect.capabilities, "transactional_ddl") is True
        result = deploy_executor.apply(
            make_plan(deps, tmp_path, "tx"),
            conn,
            dialect,
            manifest=make_manifest(deps),
            audit_schema="main",
            allow_destructive=True,
        )
        assert field(result, "status") == "error"
        assert statuses(result) == ["rolled_back", "error", "skipped"]
        assert not table_exists(conn, "t1")
        assert not table_exists(conn, "t3")
    finally:
        conn.close()


def test_non_transactional_keeps_earlier_steps(deps, tmp_path):
    conn = make_connection(deps, tmp_path, "ntx")
    try:
        dialect_core = deps["dialect_core"]
        dialect = non_transactional_dialect(dialect_core)
        assert isinstance(dialect, dialect_core.BaseDialect)
        assert field(dialect.capabilities, "transactional_ddl") is False
        result = deploy_executor.apply(
            make_plan(deps, tmp_path, "ntx"),
            conn,
            dialect,
            manifest=make_manifest(deps),
            audit_schema="main",
            allow_destructive=True,
        )
        assert field(result, "status") == "error"
        assert statuses(result) == ["success", "error", "skipped"]
        assert table_exists(conn, "t1")
        assert not table_exists(conn, "t3")
    finally:
        conn.close()