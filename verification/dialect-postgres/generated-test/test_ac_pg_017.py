# hotdocs-criterion: sha256:c015076bc30d395b824e61fff422f7e4522822bfef241d4ea4cc357acc680436
"""AC-PG-017: PostgreSQL index methods/opclasses, extensions, opclasses and
schemas introspection, and create_extension rendering (R-PG-013)."""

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


def _load_manifest_types():
    gen = next(
        p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _psycopg():
    return pytest.importorskip("psycopg")


def _connect(psycopg, dsn):
    return psycopg.connect(dsn, autocommit=True)


def _dsn_with_db(dsn, dbname):
    from psycopg.conninfo import make_conninfo

    return make_conninfo(dsn, dbname=dbname)


def _execute(conn, sql, params=None):
    cur = conn.cursor()
    try:
        if params is None:
            cur.execute(sql)
        else:
            cur.execute(sql, params)
    finally:
        cur.close()


def _query(conn, sql, params=None):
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
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if all(k in entry and entry[k] == v for k, v in expected.items()):
            return True
    return False


def _schema_names(entries):
    names = set()
    for entry in entries:
        if isinstance(entry, str):
            names.add(entry)
        elif isinstance(entry, dict):
            for key in ("schema_name", "name", "schema"):
                if key in entry:
                    names.add(entry[key])
                    break
    return names


def test_ac_pg_017_index_method_opclass_extensions_schemas():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = _psycopg()

    admin = _connect(psycopg, dsn)
    dbname = "dmt_t_" + uuid.uuid4().hex[:16]
    created = False
    try:
        priv = _query(
            admin,
            "SELECT rolcreatedb OR rolsuper AS ok FROM pg_roles WHERE rolname = current_user",
        )
        if not priv or not priv[0]["ok"]:
            pytest.skip("role cannot create databases")
        try:
            _execute(admin, "CREATE DATABASE " + dbname)
        except Exception as exc:  # insufficient privilege
            if "permission" in str(exc).lower() or "privilege" in str(exc).lower():
                pytest.skip("role cannot create databases: " + str(exc))
            raise
        created = True

        conn = _connect(psycopg, _dsn_with_db(dsn, dbname))
        try:
            avail = _query(
                conn,
                "SELECT 1 AS one FROM pg_available_extensions WHERE name = 'pg_trgm'",
            )
            if not avail:
                pytest.skip("pg_trgm is not available on this server")

            suffix = uuid.uuid4().hex[:10]
            s = "dmt_s_" + suffix
            x = "dmt_x_" + suffix
            e = "dmt_e_" + suffix
            _execute(conn, "CREATE SCHEMA " + s)
            _execute(conn, "CREATE SCHEMA " + x)
            _execute(conn, "CREATE SCHEMA " + e)
            _execute(conn, "CREATE EXTENSION pg_trgm SCHEMA " + x)

            mt = _load_manifest_types()
            opclass = x + ".gin_trgm_ops"
            ix_l = mt.Index(
                name="ix_l",
                columns=["label"],
                unique=False,
                postgres={"method": "gin", "opclass": [opclass]},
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
            )

            d = dialect_postgres.dialect()

            for stmt in d.create_table(node, {}, indexes=False):
                _execute(conn, stmt)

            ix_l_sql = d.create_index(node, ix_l)
            assert ix_l_sql == [
                "CREATE INDEX ix_l ON " + s + ".t USING gin (label " + opclass + ")"
            ]
            for stmt in ix_l_sql:
                _execute(conn, stmt)
            for stmt in d.create_index(node, ix_i):
                _execute(conn, stmt)

            queries = d.introspection_queries([s])
            rows = {}
            for qname, sql in queries.items():
                rows[qname] = _query(conn, sql)
            catalog = d.build_catalog(rows)

            nodes = field(catalog, "nodes")
            matches = [
                n
                for n in nodes.values()
                if str(field(n, "name")).lower() == "t"
                and str(field(n, "schema")).lower() == s.lower()
            ]
            assert len(matches) == 1, list(nodes.keys())
            t = matches[0]
            idx = {field(i, "name"): i for i in field(t, "indexes")}
            assert "ix_l" in idx and "ix_i" in idx, list(idx)
            assert field(idx["ix_l"], "postgres") == {
                "method": "gin",
                "opclass": [opclass],
            }
            assert field(idx["ix_i"], "postgres") is None

            platform = field(catalog, "platform")
            assert platform is not None
            pg = platform["postgres"]
            assert _includes(pg["extensions"], {"name": "pg_trgm", "schema": x}), pg[
                "extensions"
            ]
            assert _includes(
                pg["opclasses"],
                {
                    "name": "gin_trgm_ops",
                    "schema": x,
                    "method": "gin",
                    "is_visible": False,
                },
            )
            names = _schema_names(pg["schemas"])
            for wanted in (s, x, e, "public"):
                assert wanted in names, (wanted, sorted(names))

            assert d.create_extension("pg_trgm", "ext") == [
                "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"
            ]
        finally:
            conn.close()
    finally:
        if created:
            try:
                _execute(
                    admin,
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = %s AND pid <> pg_backend_pid()",
                    (dbname,),
                )
            except Exception:
                pass
            _execute(admin, "DROP DATABASE IF EXISTS " + dbname)
        admin.close()