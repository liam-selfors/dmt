# hotdocs-criterion: sha256:9cb87e9d35e64ec0740759a5d6899c1a5d906f0d68657d2e05c9198df984a8d1
"""AC-PG-017: create_index renders method and schema-qualified opclass; introspection
reads method/opclass per index plus installed extensions and operator classes."""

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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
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


def _connect(dsn):
    try:
        import psycopg  # type: ignore

        conn = psycopg.connect(dsn, autocommit=True)
        return conn
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def _execute(conn, sql, params=None):
    cur = conn.cursor()
    try:
        if params is None:
            cur.execute(sql)
        else:
            cur.execute(sql, params)
        if cur.description is None:
            return []
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]
    finally:
        cur.close()


def _includes(entries, expected):
    for entry in entries or []:
        try:
            if all(field(entry, k) == v for k, v in expected.items()):
                return True
        except (KeyError, AttributeError):
            continue
    return False


def test_ac_pg_017_gin_trgm_opclass_roundtrip():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")

    mt = _load_dependency("manifest-types")
    conn = _connect(dsn)

    suffix = uuid.uuid4().hex[:12]
    s = "dmt_ac017_s_" + suffix
    x = "dmt_ac017_x_" + suffix

    existing = _execute(
        conn,
        "SELECT n.nspname AS schema FROM pg_extension e "
        "JOIN pg_namespace n ON n.oid = e.extnamespace WHERE e.extname = 'pg_trgm'",
    )
    if existing:
        conn.close()
        pytest.skip("pg_trgm is already installed in schema " + str(existing[0]["schema"]))

    created_extension = False
    try:
        _execute(conn, "CREATE SCHEMA " + s)
        _execute(conn, "CREATE SCHEMA " + x)
        try:
            _execute(conn, "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA " + x)
        except Exception as exc:  # extension not available on this server
            pytest.skip("cannot create pg_trgm: " + str(exc))
        created_extension = True

        d = dialect_postgres.dialect()

        ix_l = mt.Index(
            name="ix_l",
            columns=["label"],
            unique=False,
            postgres={"method": "gin", "opclass": [x + ".gin_trgm_ops"]},
        )
        ix_i = mt.Index(name="ix_i", columns=["id"], unique=False)
        node = mt.Node(
            unique_id="entity.p.t",
            resource_type="entity",
            package="p",
            name="t",
            schema=s,
            columns=[
                mt.Column(name="id", type="bigint"),
                mt.Column(name="label", type="string"),
            ],
            indexes=[ix_l, ix_i],
            original_file_path="models/t.yml",
        )

        for stmt in d.create_table(node, {}, indexes=False):
            _execute(conn, stmt)

        ix_l_sql = d.create_index(node, ix_l)
        assert ix_l_sql == [
            "CREATE INDEX ix_l ON " + s + ".t USING gin (label " + x + ".gin_trgm_ops)"
        ]
        for stmt in ix_l_sql:
            _execute(conn, stmt)
        for stmt in d.create_index(node, ix_i):
            _execute(conn, stmt)

        queries = d.introspection_queries([s])
        rows = {}
        for qname, sql in queries.items():
            rows[qname] = _execute(conn, sql)
        catalog = d.build_catalog(rows)

        nodes = field(catalog, "nodes")
        matches = [
            n
            for n in nodes.values()
            if str(field(n, "name")).lower() == "t"
            and str(field(n, "schema")).lower() == s.lower()
        ]
        assert len(matches) == 1, list(nodes.keys())
        table = matches[0]
        indexes = {field(i, "name"): i for i in field(table, "indexes")}
        assert "ix_l" in indexes and "ix_i" in indexes, list(indexes.keys())

        pg_l = field(indexes["ix_l"], "postgres")
        assert pg_l is not None
        assert field(pg_l, "method") == "gin"
        assert list(field(pg_l, "opclass")) == [x + ".gin_trgm_ops"]
        assert field(indexes["ix_i"], "postgres") is None

        platform = field(catalog, "platform")
        assert platform is not None
        pg = field(platform, "postgres")
        extensions = field(pg, "extensions")
        opclasses = field(pg, "opclasses")
        assert _includes(extensions, {"name": "pg_trgm", "schema": x}), extensions
        assert _includes(
            opclasses,
            {"name": "gin_trgm_ops", "schema": x, "method": "gin", "is_visible": False},
        ), [o for o in opclasses if field(o, "name") == "gin_trgm_ops"]

        assert d.create_extension("pg_trgm", "ext") == [
            "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"
        ]
    finally:
        try:
            _execute(conn, "DROP SCHEMA IF EXISTS " + s + " CASCADE")
        finally:
            try:
                if created_extension:
                    _execute(conn, "DROP EXTENSION IF EXISTS pg_trgm")
            finally:
                try:
                    _execute(conn, "DROP SCHEMA IF EXISTS " + x + " CASCADE")
                finally:
                    conn.close()