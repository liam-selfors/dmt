# hotdocs-criterion: sha256:aae100f77bceb3c04b881b54e8c3711523999f8affe433a234e60c0467abe7a9
import dataclasses
import importlib.util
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


def gen_dirs():
    """Candidate gen directories, most specific first (never raises)."""
    candidates = []
    try:
        here = Path(deploy_executor.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p)
                break
        for p in here.parents:
            if (p / "gen").is_dir():
                candidates.append(p / "gen")
                break
    except Exception:
        pass
    try:
        if (Path.cwd() / "gen").is_dir():
            candidates.append(Path.cwd() / "gen")
    except Exception:
        pass
    try:
        for p in Path(__file__).resolve().parents:
            if (p / "gen").is_dir():
                candidates.append(p / "gen")
                break
    except Exception:
        pass
    return candidates


def dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat, module_name
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg, module_name
    return None, module_name


def load_dep(slug):
    path, module_name = dep_path(slug)
    assert path is not None, "dependency not found: " + slug
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


@dataclasses.dataclass
class _FallbackTargetConfig:
    profile_name: str = None
    target_name: str = None
    type: str = None
    schema: str = None
    database: str = None
    threads: int = 1
    credentials: dict = dataclasses.field(default_factory=dict)


def make_target():
    kwargs = dict(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )
    path, _ = dep_path("project-config")
    if path is not None:
        try:
            project_config = load_dep("project-config")
            cls = getattr(project_config, "TargetConfig", None)
            if cls is not None:
                return cls(**kwargs)
        except Exception:
            pass
    return _FallbackTargetConfig(**kwargs)


class RecordingConnection:
    """Delegates to a real Connection, recording every SQL text it is given."""

    def __init__(self, inner):
        self._inner = inner
        self.statements = []

    def execute(self, sql, params=None):
        self.statements.append(sql)
        return self._inner.execute(sql, params)

    def query(self, sql, params=None):
        self.statements.append(sql)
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
        return getattr(self._inner, name)


def audit_table_names(conn):
    rows = conn.query(
        "SELECT table_name FROM information_schema.tables "
        "WHERE lower(table_schema) = 'dmt_meta'"
    )
    return {str(r["table_name"]).lower() for r in rows}


def test_ac_exec_002_audit_tables_created_once_and_runs_recorded():
    manifest_types = load_dep("manifest-types")
    dialect_core = load_dep("dialect-core")
    connectors = load_dep("connectors")
    migration_planner = load_dep("migration-planner")

    manifest = manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )

    def empty_plan():
        return migration_planner.Plan(
            metadata=manifest_types.new_metadata(),
            project_name="shop",
            target_name="dev",
            adapter_type="duckdb",
            steps=[],
            summary={"additive": 0, "safe": 0, "destructive": 0},
            has_destructive=False,
            enforcement={},
            warnings=[],
            unmanaged=[],
        )

    conn = connectors.connect(make_target())
    try:
        dialect = dialect_core.BaseDialect()

        # First run
        first_conn = RecordingConnection(conn)
        result1 = deploy_executor.apply(
            empty_plan(), first_conn, dialect,
            manifest=manifest, audit_schema="dmt_meta",
        )
        assert field(result1, "status") == "success"

        names = audit_table_names(conn)
        assert "dmt_audit" in names
        assert "dmt_deploy_lock" in names

        # Second run: must not try to create the audit tables again
        second_conn = RecordingConnection(conn)
        result2 = deploy_executor.apply(
            empty_plan(), second_conn, dialect,
            manifest=manifest, audit_schema="dmt_meta",
        )
        assert field(result2, "status") == "success"

        recreated = [
            s for s in second_conn.statements
            if isinstance(s, str)
            and " ".join(s.split()).upper().startswith("CREATE TABLE")
            and ("DMT_AUDIT" in s.upper() or "DMT_DEPLOY_LOCK" in s.upper())
        ]
        assert recreated == [], "second run re-created audit tables: " + repr(recreated)

        id1 = field(result1, "invocation_id")
        id2 = field(result2, "invocation_id")
        assert id1 and id2
        assert id1 != id2

        audit_rows = conn.query("SELECT invocation_id FROM dmt_meta.dmt_audit")
        audit_ids = [r["invocation_id"] for r in audit_rows]
        assert sorted(audit_ids) == sorted([id1, id2])

        lock_rows = conn.query("SELECT COUNT(*) AS n FROM dmt_meta.dmt_deploy_lock")
        assert int(lock_rows[0]["n"]) == 0
    finally:
        conn.close()