# hotdocs-criterion: sha256:722bc2eeffa9c73d865032a7bcb4144a316978b4c5360af4e7bc6e9548637e6b
import importlib.util
import os
import sys
import uuid
from pathlib import Path

import pytest

import dialect_postgres


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _connect(dsn):
    try:
        import psycopg  # type: ignore

        return psycopg.connect(dsn, autocommit=True)
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def _execute(conn, sql):
    cur = conn.cursor()
    try:
        cur.execute(sql)
    finally:
        cur.close()


def _fetch(conn, sql):
    cur = conn.cursor()
    try:
        cur.execute(sql)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]
    finally:
        cur.close()


def _as_dict(value):
    if value is None or isinstance(value, dict):
        return value
    return {k: getattr(value, k) for k in ("method", "opclass")}


def _contains(entries, expected):
    for e in entries or []:
        try:
            if all(field(e, k) == v for k, v in expected.items()):
                return True
        except (KeyError, AttributeError):
            continue
    return False


def test_ac_pg_017_index_methods_opclasses_and_extensions():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")

    conn = _connect(dsn)
    s = "dmt_ac17_s_" + uuid.uuid4().hex[:10]
    x = "dmt_ac17_x_" + uuid.uuid4().hex[:10]
    created_ext = False
    try:
        installed = _fetch(
            conn,
            "SELECT n.nspname AS schema FROM pg_extension e "
            "JOIN pg_namespace n ON n.oid = e.extnamespace "
            "WHERE e.extname = 'pg_trgm'",
        )
        if installed:
            pytest.skip("pg_trgm is already installed in another schema")
        available = _fetch(
            conn, "SELECT name FROM pg_available_extensions WHERE name = 'pg_trgm'"
        )
        if not available:
            pytest.skip("pg_trgm is not available on this server")

        _execute(conn, "CREATE SCHEMA " + s)
        _execute(conn, "CREATE SCHEMA " + x)
        _execute(conn, "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA " + x)
        created_ext = True

        mt = _manifest_types()
        node_dict = {
            "unique_id": "entity.p.t", "resource_type": "entity", "package": "p",
            "name": "t", "database": None, "schema": s, "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None,
            "meta": {},
            "columns": [
                {"name": "id", "type": "bigint", "nullable": True, "default": None,
                 "identity": False, "description": "", "classification": None,
                 "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
                {"name": "label", "type": "string", "nullable": True, "default": None,
                 "identity": False, "description": "", "classification": None,
                 "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
            ],
            "primary_key": None, "unique_keys": [], "foreign_keys": [], "checks": [],
            "indexes": [
                {"name": "ix_l", "columns": ["label"], "unique": False,
                 "postgres": {"method": "gin", "opclass": [x + ".gin_trgm_ops"]}},
                {"name": "ix_i", "columns": ["id"], "unique": False},
            ],
            "physical": {}, "grants": [], "renamed_from": None,
            "original_file_path": "models/t.yml",
        }
        manifest = mt.manifest_from_dict({
            "metadata": mt.new_metadata(),
            "project_name": "p", "target_name": "dev", "adapter_type": "postgres",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.p.t": node_dict},
        })
        node = field(manifest, "nodes")["entity.p.t"]
        indexes = {field(i, "name"): i for i in field(node, "indexes")}

        d = dialect_postgres.dialect()
        d.bind(manifest)

        for stmt in d.create_table(node, {}, indexes=False):
            _execute(conn, stmt)

        ix_l_sql = d.create_index(node, indexes["ix_l"])
        assert ix_l_sql == [
            "CREATE INDEX ix_l ON " + s + ".t USING gin (label " + x + ".gin_trgm_ops)"
        ]
        ix_i_sql = d.create_index(node, indexes["ix_i"])
        for stmt in list(ix_l_sql) + list(ix_i_sql):
            _execute(conn, stmt)

        queries = d.introspection_queries([s])
        rows = {name: _fetch(conn, sql) for name, sql in queries.items()}
        catalog = d.build_catalog(rows)

        tnode = None
        for n in field(catalog, "nodes").values():
            if str(field(n, "name")).lower() == "t" and str(field(n, "schema")).lower() == s:
                tnode = n
        assert tnode is not None
        cat_ix = {str(field(i, "name")).lower(): i for i in field(tnode, "indexes")}
        assert _as_dict(field(cat_ix["ix_l"], "postgres")) == {
            "method": "gin", "opclass": [x + ".gin_trgm_ops"]
        }
        assert field(cat_ix["ix_i"], "postgres") is None

        platform = field(catalog, "platform")
        pg = field(platform, "postgres")
        assert _contains(field(pg, "extensions"), {"name": "pg_trgm", "schema": x})
        assert _contains(
            field(pg, "opclasses"),
            {"name": "gin_trgm_ops", "schema": x, "method": "gin", "is_visible": False},
        )

        assert d.create_extension("pg_trgm", "ext") == [
            "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"
        ]
    finally:
        try:
            _execute(conn, "DROP SCHEMA IF EXISTS " + s + " CASCADE")
        except Exception:
            pass
        if created_ext:
            try:
                _execute(conn, "DROP EXTENSION IF EXISTS pg_trgm")
            except Exception:
                pass
        try:
            _execute(conn, "DROP SCHEMA IF EXISTS " + x + " CASCADE")
        except Exception:
            pass
        conn.close()