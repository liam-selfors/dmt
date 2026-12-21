# hotdocs-criterion: sha256:3b897e2deeff556b66630a4e88a776d2ed2446dce21d416126f3a77db040f179
"""AC-EXEC-004: transactional vs non-transactional failure handling in apply.

Given a transactional connection (DuckDB) and a plan of three steps where
step 2 is invalid SQL, when apply is called with allow_destructive True,
then the result status is error, steps are rolled_back, error, skipped and
the table created by step 1 does not exist; and with a BaseDialect subclass
whose transactional_ddl is false the steps are success, error, skipped and
step 1's table exists.
"""

import dataclasses
import importlib.util
import json
import os
import sys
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


def load_package(path, module_name):
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=[str(Path(path).parent)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dirs():
    starts = []
    try:
        starts.append(Path(deploy_executor.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    found = []
    seen = set()
    for start in starts:
        for p in [start] + list(start.parents):
            candidates = []
            if p.name == "gen":
                candidates.append(p)
            try:
                if (p / "gen").is_dir():
                    candidates.append(p / "gen")
            except OSError:
                pass
            for c in candidates:
                key = str(c)
                if key not in seen:
                    seen.add(key)
                    found.append(c)
    return found


def _scan_sys_modules(attrs):
    for mod in list(sys.modules.values()):
        if mod is None:
            continue
        try:
            if all(hasattr(mod, a) for a in attrs):
                return mod
        except Exception:
            continue
    return None


def load_dep(slug, attrs=()):
    """Load a dependency the way the component does, sharing one copy."""
    name = slug.replace("-", "_")
    existing = sys.modules.get(name)
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (name + ".py")
        pkg = base / name / "__init__.py"
        if flat.is_file():
            path, is_pkg = flat, False
        elif pkg.is_file():
            path, is_pkg = pkg, True
        else:
            continue
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and Path(existing_file).resolve() == path.resolve():
                return existing
        if is_pkg:
            return load_package(str(path), name)
        return load_module(str(path), name)
    if existing is not None:
        return existing
    if attrs:
        mod = _scan_sys_modules(attrs)
        if mod is not None:
            return mod
    return None


# ---------------------------------------------------------------- fallbacks


class _FallbackQueryError(Exception):
    def __init__(self, sql, message):
        super().__init__(message)
        self.sql = sql
        self.message = message


class _DuckConnection:
    """A Connection per the connectors interface, over a raw DuckDB connection."""

    adapter_type = "duckdb"

    def __init__(self):
        import duckdb

        self.raw = duckdb.connect(database=":memory:", read_only=False)

    def execute(self, sql, params=None):
        try:
            if params is None:
                self.raw.execute(sql)
            else:
                self.raw.execute(sql, list(params))
        except Exception as exc:
            raise _FallbackQueryError(sql, str(exc))

    def query(self, sql, params=None):
        try:
            if params is None:
                self.raw.execute(sql)
            else:
                self.raw.execute(sql, list(params))
            desc = self.raw.description or []
            rows = self.raw.fetchall()
        except Exception as exc:
            raise _FallbackQueryError(sql, str(exc))
        names = [d[0].lower() for d in desc]
        return [dict(zip(names, r)) for r in rows]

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


@dataclasses.dataclass
class _PlanStep:
    index: int
    phase: str
    kind: str
    classification: str
    unique_id: str
    relation_key: str
    sql: str
    description: str
    reasons: list = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class _Plan:
    metadata: dict
    project_name: str
    target_name: str
    adapter_type: str
    steps: list
    summary: dict
    has_destructive: bool
    enforcement: dict
    warnings: list
    unmanaged: list


# ---------------------------------------------------------------- fixtures


@pytest.fixture(scope="module")
def deps():
    manifest_types = load_dep(
        "manifest-types", ("manifest_from_dict", "new_metadata", "manifest_to_dict")
    )
    if manifest_types is None:
        nodes = deploy_executor.audit_nodes("dmt_meta")
        manifest_types = sys.modules.get(type(nodes[0]).__module__)
        if manifest_types is None or not hasattr(manifest_types, "manifest_from_dict"):
            manifest_types = _scan_sys_modules(("manifest_from_dict", "new_metadata"))
    dialect_core = load_dep("dialect-core", ("BaseDialect", "Capabilities"))
    if dialect_core is None:
        dialect_core = _scan_sys_modules(("BaseDialect", "Capabilities"))
    migration_planner = load_dep("migration-planner", ("read_plan", "plan_to_dict"))
    connectors = load_dep("connectors", ("connect", "driver_for", "QueryError"))
    assert manifest_types is not None, "manifest-types not found"
    assert dialect_core is not None, "dialect-core not found"
    return types.SimpleNamespace(
        connectors=connectors,
        dialect_core=dialect_core,
        migration_planner=migration_planner,
        manifest_types=manifest_types,
    )


def _make_target():
    values = dict(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )
    project_config = load_dep("project-config", ("TargetConfig",))
    if project_config is not None:
        try:
            return project_config.TargetConfig(**values)
        except Exception:
            pass
    return types.SimpleNamespace(**values)


def _connect(deps):
    if deps.connectors is not None:
        try:
            return deps.connectors.connect(_make_target())
        except Exception:
            pass
    return _DuckConnection()


def _non_transactional_dialect(dialect_core):
    base_cls = dialect_core.BaseDialect

    def _base_capabilities(instance):
        for klass in base_cls.__mro__:
            if "capabilities" in klass.__dict__:
                attr = klass.__dict__["capabilities"]
                if isinstance(attr, property):
                    return attr.fget(instance)
                return attr
        raise AttributeError("BaseDialect has no capabilities")

    class NonTransactionalDialect(base_cls):
        @property
        def capabilities(self):
            base = self.__dict__.get("_ac_exec_004_caps")
            if base is None:
                base = _base_capabilities(self)
            return dataclasses.replace(base, transactional_ddl=False)

        @capabilities.setter
        def capabilities(self, value):
            self.__dict__["_ac_exec_004_caps"] = value

    return NonTransactionalDialect()


T1 = "ac_exec_004_t1"
T3 = "ac_exec_004_t3"


def _step(index, sql, name):
    return {
        "index": index,
        "phase": "create_table",
        "kind": "create_table",
        "classification": "additive",
        "unique_id": "entity.shop." + name,
        "relation_key": "main." + name,
        "sql": sql,
        "description": "create table main." + name,
        "reasons": [],
    }


def _make_plan(deps, tmp_path):
    steps = [
        _step(1, "CREATE TABLE " + T1 + " (id INTEGER)", T1),
        _step(2, "CREATE TABLEX this is not valid sql (", "broken"),
        _step(3, "CREATE TABLE " + T3 + " (id INTEGER)", T3),
    ]
    plan_dict = {
        "metadata": deps.manifest_types.new_metadata(),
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
    if deps.migration_planner is not None:
        path = tmp_path / "plan.json"
        path.write_text(json.dumps(plan_dict), encoding="utf-8")
        return deps.migration_planner.read_plan(str(path))
    d = dict(plan_dict)
    d["steps"] = [_PlanStep(**s) for s in steps]
    return _Plan(**d)


def _make_manifest(deps):
    return deps.manifest_types.manifest_from_dict(
        {
            "metadata": deps.manifest_types.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )


def _table_exists(connection, name):
    rows = connection.query(
        "SELECT COUNT(*) AS n FROM information_schema.tables WHERE table_name = ?",
        [name],
    )
    return int(field(rows[0], "n")) > 0


def _run(deps, tmp_path, dialect):
    connection = _connect(deps)
    try:
        result = deploy_executor.apply(
            _make_plan(deps, tmp_path),
            connection,
            dialect,
            manifest=_make_manifest(deps),
            audit_schema="dmt_meta",
            allow_destructive=True,
        )
        steps = sorted(field(result, "steps"), key=lambda s: field(s, "index"))
        statuses = [field(s, "status") for s in steps]
        t1 = _table_exists(connection, T1)
        t3 = _table_exists(connection, T3)
        return result, statuses, t1, t3
    finally:
        connection.close()


def test_transactional_failure_rolls_back_earlier_steps(deps, tmp_path):
    dialect = deps.dialect_core.BaseDialect()
    assert dialect.capabilities.transactional_ddl is True

    result, statuses, t1_exists, t3_exists = _run(deps, tmp_path, dialect)

    assert field(result, "status") == "error"
    assert statuses == ["rolled_back", "error", "skipped"]
    assert t1_exists is False
    assert t3_exists is False


def test_non_transactional_failure_keeps_earlier_steps(deps, tmp_path):
    dialect = _non_transactional_dialect(deps.dialect_core)
    assert dialect.capabilities.transactional_ddl is False

    result, statuses, t1_exists, t3_exists = _run(deps, tmp_path, dialect)

    assert field(result, "status") == "error"
    assert statuses == ["success", "error", "skipped"]
    assert t1_exists is True
    assert t3_exists is False