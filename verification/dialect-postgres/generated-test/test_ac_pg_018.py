# hotdocs-criterion: sha256:90a4a8caf23a13ecb857f882aa616bd2692576c1390671013dcc2037c5a66075
"""AC-PG-018 (R-PG-013): create_index quotes the access method and each
operator class so that injected text stays inside one quoted name."""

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
    gen = next(
        p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _node_dict(schema, indexes):
    return {
        "unique_id": "entity.p.t",
        "resource_type": "entity",
        "package": "p",
        "name": "t",
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {"name": "id", "type": "bigint", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
            {"name": "label", "type": "string", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": indexes,
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/t.yml",
    }


def _build(schema, indexes):
    mt = _manifest_types()
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        },
        "project_name": "p",
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.p.t": _node_dict(schema, indexes)},
    }
    manifest = mt.manifest_from_dict(d)
    nodes = field(manifest, "nodes")
    node = nodes["entity.p.t"]
    return manifest, node


def _index(name, method, opclass):
    return {"name": name, "columns": ["label"], "unique": False,
            "postgres": {"method": method, "opclass": opclass}}


def _connect(dsn):
    try:
        import psycopg  # type: ignore

        conn = psycopg.connect(dsn, autocommit=True)
        return conn, psycopg.Error
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn, psycopg2.Error


M_METHOD = "btree (label); drop table victim; --"
O_OPCLASS = "gin_trgm_ops); drop table victim; --"


def test_quoted_method_and_opclass_cannot_inject():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")

    schema = "dmt_ac_pg_018_" + uuid.uuid4().hex[:12]
    conn, db_error = _connect(dsn)
    try:
        cur = conn.cursor()
        cur.execute("CREATE SCHEMA " + schema)
        try:
            d = dialect_postgres.dialect()
            manifest, table_node = _build(schema, [])
            if hasattr(d, "bind"):
                d.bind(manifest)
            for stmt in d.create_table(table_node, {}):
                cur.execute(stmt)
            cur.execute("CREATE TABLE " + schema + ".victim (id int)")

            _, node = _build(schema, [
                _index("ix_m", M_METHOD, [None]),
                _index("ix_o", "gin", [O_OPCLASS]),
            ])
            indexes = field(node, "indexes")
            ix_m = next(i for i in indexes if field(i, "name") == "ix_m")
            ix_o = next(i for i in indexes if field(i, "name") == "ix_o")

            got_m = d.create_index(node, ix_m)
            got_o = d.create_index(node, ix_o)

            assert list(got_m) == [
                "CREATE INDEX ix_m ON " + schema
                + '.t USING "btree (label); drop table victim; --" (label)'
            ]
            assert list(got_o) == [
                "CREATE INDEX ix_o ON " + schema
                + '.t USING gin (label "gin_trgm_ops); drop table victim; --")'
            ]

            for stmt in list(got_m) + list(got_o):
                with pytest.raises(db_error):
                    cur.execute(stmt)

            cur.execute("SELECT to_regclass(%s)", (schema + ".victim",))
            row = cur.fetchone()
            assert row is not None and row[0] is not None, "s.victim was dropped"
        finally:
            try:
                cur.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
            except Exception:
                pass
    finally:
        conn.close()


def test_opclass_schema_part_is_quoted_and_plain_opclass_as_written():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")

    schema = "s"
    d = dialect_postgres.dialect()
    _, node = _build(schema, [
        _index("ix_q", "gin", ["My Ext.gin_trgm_ops"]),
        _index("ix_p", "btree", ["text_pattern_ops"]),
    ])
    indexes = field(node, "indexes")
    ix_q = next(i for i in indexes if field(i, "name") == "ix_q")
    ix_p = next(i for i in indexes if field(i, "name") == "ix_p")

    got_q = d.create_index(node, ix_q)
    got_p = d.create_index(node, ix_p)

    assert any('USING gin (label "My Ext".gin_trgm_ops)' in s for s in got_q), got_q
    assert any("USING btree (label text_pattern_ops)" in s for s in got_p), got_p