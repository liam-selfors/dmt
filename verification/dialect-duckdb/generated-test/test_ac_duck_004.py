# hotdocs-criterion: sha256:ccf8ac1245cffb28c6b2be3a8da15a774004360493193f351d29d6644a62ae91
import importlib.util
import os
import sys
from pathlib import Path

import duckdb

import dialect_duckdb


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dialect_duckdb.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _build_node():
    manifest_types = _load_dependency("manifest-types")
    node = {
        "unique_id": "entity.shop.t",
        "resource_type": "entity",
        "package": "shop",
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
    manifest_dict = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": node},
    }
    manifest = manifest_types.manifest_from_dict(manifest_dict)
    nodes = field(manifest, "nodes")
    return manifest, nodes["entity.shop.t"]


def _rows(con, sql):
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def test_ac_duck_004_identity_via_sequence():
    manifest, node = _build_node()
    d = dialect_duckdb.dialect()
    d.bind(manifest)

    modes = {"pk_t": "native"}
    statements = d.create_table(node, modes)
    assert statements[0] == "CREATE SEQUENCE IF NOT EXISTS main.t_id_seq"

    con = duckdb.connect(":memory:")
    try:
        for stmt in statements:
            con.execute(stmt)
        con.execute("INSERT INTO main.t (name) VALUES ('a')")
        con.execute("INSERT INTO main.t (name) VALUES ('b')")
        ids = [r[0] for r in con.execute("SELECT id FROM main.t ORDER BY id").fetchall()]
        assert ids == [1, 2]

        queries = d.introspection_queries(["main"])
        rows = {}
        for qname, sql in queries.items():
            rows[qname] = _rows(con, sql)
        catalog = d.build_catalog(rows)
    finally:
        con.close()

    cat_nodes = field(catalog, "nodes")
    cat_values = list(cat_nodes.values()) if isinstance(cat_nodes, dict) else list(cat_nodes)
    matches = [
        n for n in cat_values
        if str(field(n, "name")).lower() == "t" and str(field(n, "schema")).lower() == "main"
    ]
    assert len(matches) == 1
    columns = field(matches[0], "columns")
    id_cols = [c for c in columns if str(field(c, "name")).lower() == "id"]
    assert len(id_cols) == 1
    id_col = id_cols[0]
    assert field(id_col, "identity") is True
    assert field(id_col, "default") is None

    drop_statements = d.drop_table(node)
    assert drop_statements[-1] == "DROP SEQUENCE IF EXISTS main.t_id_seq"