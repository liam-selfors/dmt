# hotdocs-criterion: sha256:a690a37cc53083979d98b85f7d1c770861af12bc5163f052047a5469d2f5d51b
import importlib.util
import os
import sys
import uuid
from pathlib import Path

import pytest

import dialect_postgres


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _driver():
    try:
        import psycopg  # noqa: F401

        return "psycopg3", psycopg
    except ImportError:
        pass
    try:
        import psycopg2  # noqa: F401

        return "psycopg2", psycopg2
    except ImportError:
        pass
    return None, None


def _connect(dsn):
    kind, mod = _driver()
    if kind is None:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    if kind == "psycopg3":
        conn = mod.connect(dsn, autocommit=True)
    else:
        conn = mod.connect(dsn)
        conn.autocommit = True
    return conn, mod.Error


def _make_node(mt, schema, indexes):
    return mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        database=None,
        schema=schema,
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            mt.Column(name="id", type="bigint"),
            mt.Column(name="label", type="string"),
        ],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=indexes,
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=None,
    )


def _victim_exists(conn, schema):
    cur = conn.cursor()
    try:
        cur.execute("SELECT to_regclass(%s)", (schema + ".victim",))
        row = cur.fetchone()
    finally:
        cur.close()
    return row is not None and row[0] is not None


def test_ac_pg_018_method_and_opclass_are_quoted_as_names():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")

    mt = _load_dependency("manifest-types")
    d = dialect_postgres.dialect()

    schema = "dmt_ac_pg_018_" + uuid.uuid4().hex[:12]
    conn, db_error = _connect(dsn)
    try:
        cur = conn.cursor()
        try:
            cur.execute("CREATE SCHEMA " + schema)
        finally:
            cur.close()
        try:
            base_node = _make_node(mt, schema, [])
            for stmt in d.create_table(base_node, {}):
                cur = conn.cursor()
                try:
                    cur.execute(stmt)
                finally:
                    cur.close()
            cur = conn.cursor()
            try:
                cur.execute("CREATE TABLE " + schema + ".victim (id int)")
            finally:
                cur.close()
            assert _victim_exists(conn, schema)

            ix_m = mt.Index(
                name="ix_m",
                columns=["label"],
                unique=False,
                postgres={"method": "btree (label); drop table victim; --", "opclass": [None]},
            )
            ix_o = mt.Index(
                name="ix_o",
                columns=["label"],
                unique=False,
                postgres={"method": "gin", "opclass": ["gin_trgm_ops); drop table victim; --"]},
            )
            node = _make_node(mt, schema, [ix_m, ix_o])

            got_m = d.create_index(node, ix_m)
            got_o = d.create_index(node, ix_o)

            expected_m = [
                "CREATE INDEX ix_m ON " + schema + '.t USING "btree (label); drop table victim; --" (label)'
            ]
            expected_o = [
                "CREATE INDEX ix_o ON " + schema + '.t USING gin (label "gin_trgm_ops); drop table victim; --")'
            ]
            assert list(got_m) == expected_m
            assert list(got_o) == expected_o

            for stmt in list(got_m) + list(got_o):
                cur = conn.cursor()
                try:
                    with pytest.raises(db_error):
                        cur.execute(stmt)
                finally:
                    cur.close()

            assert _victim_exists(conn, schema), "s.victim was dropped"

            ix_q = mt.Index(
                name="ix_q",
                columns=["label"],
                unique=False,
                postgres={"method": "gin", "opclass": ["My Ext.gin_trgm_ops"]},
            )
            ix_p = mt.Index(
                name="ix_p",
                columns=["label"],
                unique=False,
                postgres={"method": "btree", "opclass": ["text_pattern_ops"]},
            )
            node2 = _make_node(mt, schema, [ix_q, ix_p])
            got_q = "\n".join(d.create_index(node2, ix_q))
            got_p = "\n".join(d.create_index(node2, ix_p))
            assert 'USING gin (label "My Ext".gin_trgm_ops)' in got_q
            assert "USING btree (label text_pattern_ops)" in got_p
        finally:
            cur = conn.cursor()
            try:
                cur.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
            finally:
                cur.close()
    finally:
        conn.close()