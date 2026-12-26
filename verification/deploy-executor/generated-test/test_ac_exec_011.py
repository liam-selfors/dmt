# hotdocs-criterion: sha256:10c5c687f9898a78437700937b624f7848c87744c3ef54a7cc211b8715dd6cca
import importlib.util
import json
import sys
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


def gen_dir():
    for p in Path(deploy_executor.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return Path(deploy_executor.__file__).resolve().parent.parent


def load_dep(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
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


class Target:
    """Stand-in for a TargetConfig: attribute and mapping access both work."""

    def __init__(self, **kw):
        self._d = dict(kw)
        for k, v in kw.items():
            setattr(self, k, v)

    def __getitem__(self, key):
        return self._d[key]

    def get(self, key, default=None):
        return self._d.get(key, default)

    def __contains__(self, key):
        return key in self._d


class RecordingConnection:
    def __init__(self, inner):
        self._inner = inner
        self.recorded = []

    def execute(self, sql, params=None):
        self.recorded.append(sql)
        if params is None:
            return self._inner.execute(sql)
        return self._inner.execute(sql, params)

    def query(self, sql, params=None):
        if params is None:
            return self._inner.query(sql)
        return self._inner.query(sql, params)

    def begin(self):
        return self._inner.begin()

    def commit(self):
        return self._inner.commit()

    def rollback(self):
        return self._inner.rollback()

    def close(self):
        return self._inner.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._inner, name)


def make_dialect_class(dialect_core):
    class SchemaListingDialect(dialect_core.BaseDialect):
        def introspection_queries(self, schemas, database=None):
            queries = dict(super().introspection_queries(schemas, database))
            queries["schemas"] = (
                "SELECT 'main' AS schema_name UNION ALL SELECT 'dmt_meta' AS schema_name"
            )
            return queries

        def fold_identifier(self, name):
            return name.lower()

    return SchemaListingDialect


def norm(sql):
    return sql.strip().rstrip(";").strip()


def make_connection(connectors):
    target = Target(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )
    return connectors.connect(target)


def make_manifest(manifest_types):
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    })


def make_empty_plan(tmp_path, manifest_types, migration_planner, n):
    d = {
        "metadata": manifest_types.new_metadata(),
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
    path = tmp_path / ("plan" + str(n) + ".json")
    path.write_text(json.dumps(d), encoding="utf-8")
    return migration_planner.read_plan(str(path))


def table_exists(conn, schema, table):
    rows = conn.query(
        "SELECT table_schema, table_name FROM information_schema.tables"
    )
    for r in rows:
        if (str(r["table_schema"]).lower() == schema.lower()
                and str(r["table_name"]).lower() == table.lower()):
            return True
    return False


def test_ac_exec_011_schemas_query_skips_create_schema(tmp_path):
    connectors = load_dep("connectors")
    dialect_core = load_dep("dialect-core")
    manifest_types = load_dep("manifest-types")
    migration_planner = load_dep("migration-planner")

    inner = make_connection(connectors)
    try:
        inner.execute("CREATE SCHEMA dmt_meta")
        conn = RecordingConnection(inner)
        dialect = make_dialect_class(dialect_core)()
        manifest = make_manifest(manifest_types)

        plan1 = make_empty_plan(tmp_path, manifest_types, migration_planner, 1)
        result1 = deploy_executor.apply(plan1, conn, dialect, manifest=manifest,
                                        audit_schema="dmt_meta")
        plan2 = make_empty_plan(tmp_path, manifest_types, migration_planner, 2)
        result2 = deploy_executor.apply(plan2, conn, dialect, manifest=manifest,
                                        audit_schema="DMT_META")

        recorded = [norm(s) for s in conn.recorded]
        forbidden = [norm(s) for s in dialect.create_schema("dmt_meta")]
        forbidden += [norm(s) for s in dialect.create_schema("DMT_META")]
        for stmt in forbidden:
            assert stmt not in recorded, (stmt, conn.recorded)

        assert field(result1, "status") == "success"
        assert field(result2, "status") == "success"
        assert table_exists(inner, "dmt_meta", "dmt_audit")

        # Plain BaseDialect: no schemas query, create_schema runs.
        conn.recorded.clear()
        plain = dialect_core.BaseDialect()
        plan3 = make_empty_plan(tmp_path, manifest_types, migration_planner, 3)
        result3 = deploy_executor.apply(plan3, conn, plain, manifest=manifest,
                                        audit_schema="dmt_meta2")
        recorded = [norm(s) for s in conn.recorded]
        for stmt in plain.create_schema("dmt_meta2"):
            assert norm(stmt) in recorded, (stmt, conn.recorded)
        assert table_exists(inner, "dmt_meta2", "dmt_audit")
        assert field(result3, "status") == "success"
    finally:
        inner.close()