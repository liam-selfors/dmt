# hotdocs-criterion: sha256:cdf2b8be934850d341986c7707bccb47778f4dd73a706d278b314304fa7d9a07
import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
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


def _column(name, type_, default, default_sql):
    return {
        "name": name,
        "type": type_,
        "nullable": True,
        "default": default,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
        "default_sql": default_sql,
    }


def _build_node():
    mt = _manifest_types()
    node = {
        "unique_id": "entity.p.t",
        "resource_type": "entity",
        "package": "p",
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("a", "boolean", "true", True),
            _column("b", "timestamp_tz", "current_timestamp", True),
            _column("c", "boolean", "true", False),
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/t.yml",
    }
    manifest = mt.manifest_from_dict(
        {
            "metadata": mt.new_metadata(),
            "project_name": "p",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.p.t": node},
        }
    )
    nodes = field(manifest, "nodes")
    return manifest, nodes["entity.p.t"]


def _col(node, name):
    for c in field(node, "columns"):
        if field(c, "name") == name:
            return c
    raise AssertionError("column not found: " + name)


def test_ac_dcore_020_raw_sql_defaults_rendered_verbatim():
    manifest, t = _build_node()
    dialect = dialect_core.BaseDialect()
    dialect.bind(manifest)

    create = dialect.create_table(t, {})
    assert isinstance(create, list) and create
    create_sql = next(s for s in create if s.startswith("CREATE TABLE"))

    assert "a BOOLEAN DEFAULT true" in create_sql
    b_type = dialect.render_type("timestamp_tz")
    assert "b " + b_type + " DEFAULT current_timestamp" in create_sql
    b_lines = [
        line for line in create_sql.split("\n") if line.strip().startswith("b ")
    ]
    assert len(b_lines) == 1
    assert " DEFAULT current_timestamp" in b_lines[0]
    assert "c BOOLEAN DEFAULT TRUE" in create_sql

    add = dialect.add_column(t, _col(t, "a"))
    add_sql = "\n".join(add)
    assert "DEFAULT true" in add_sql

    alter = dialect.alter_column_default(t, _col(t, "b"))
    alter_sql = "\n".join(alter)
    assert "SET DEFAULT current_timestamp" in alter_sql