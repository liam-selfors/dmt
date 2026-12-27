# hotdocs-criterion: sha256:2f2f4f43b53875974a1f905724a0a6ac42802a0ac15517b9ce4c62610af90ca4
"""AC-DUCK-004: identity column rendered via a sequence on DuckDB (R-DUCK-005)."""

import importlib.util
import os
import sys
from pathlib import Path

import duckdb

import dialect_duckdb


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
        p for p in Path(dialect_duckdb.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), "manifest_types")


def _node_dict():
    return {
        "unique_id": "entity.p.t",
        "resource_type": "entity",
        "package": "p",
        "name": "t",
        "database": None,
        "schema": "main",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "id",
                "type": "bigint",
                "nullable": False,
                "default": None,
                "identity": True,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            },
            {
                "name": "name",
                "type": "string",
                "nullable": True,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            },
        ],
        "primary_key": {"name": "pk_t", "columns": ["id"], "enforcement": "native"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/t.yml",
    }


def _build_node():
    mt = _manifest_types()
    manifest = mt.manifest_from_dict(
        {
            "metadata": mt.new_metadata(),
            "project_name": "p",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.p.t": _node_dict()},
        }
    )
    return manifest, field(manifest, "nodes")["entity.p.t"]


def _run_query(con, sql):
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def test_ac_duck_004_identity_via_sequence():
    d = dialect_duckdb.dialect()
    manifest, node = _build_node()
    try:
        d.bind(manifest)
    except Exception:
        pass

    statements = d.create_table(node, {"pk_t": "native"})
    assert statements[0] == "CREATE SEQUENCE IF NOT EXISTS main.t_id_seq"

    con = duckdb.connect(":memory:")
    try:
        for stmt in statements:
            con.execute(stmt)

        con.execute("INSERT INTO main.t (name) VALUES ('a')")
        con.execute("INSERT INTO main.t (name) VALUES ('b')")
        ids = [row[0] for row in con.execute("SELECT id FROM main.t ORDER BY id").fetchall()]
        assert ids == [1, 2]

        queries = d.introspection_queries(["main"])
        rows = {name: _run_query(con, sql) for name, sql in queries.items()}
    finally:
        con.close()

    catalog = d.build_catalog(rows)
    nodes = list(field(catalog, "nodes").values())
    matching = [n for n in nodes if str(field(n, "name")).lower() == "t"]
    assert len(matching) == 1
    cat_node = matching[0]
    columns = {str(field(c, "name")).lower(): c for c in field(cat_node, "columns")}
    assert "id" in columns
    id_col = columns["id"]
    assert field(id_col, "identity") is True
    assert field(id_col, "default") is None

    drops = d.drop_table(node)
    assert drops[-1] == "DROP SEQUENCE IF EXISTS main.t_id_seq"