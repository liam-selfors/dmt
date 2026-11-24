# hotdocs-criterion: sha256:6fca982843348dd03699930c5c8dc53cf8d3d619d33019d68dac3c6bb1c3a1b3
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _dependency(slug):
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


def _column(name, type_text, meta=None):
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta or {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, columns, package, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest(project_name, nodes):
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }


def test_ac_diff_004_type_changes_classified():
    manifest_types = _dependency("manifest-types")
    dialect_core = _dependency("dialect-core")

    class UpperDialect(dialect_core.BaseDialect):
        def render_type(self, type_text):
            return type_text.upper()

    dialect = UpperDialect()

    desired_node = _node(
        "entity.shop.t",
        "entity",
        [
            _column("a", "string(40)"),
            _column("b", "decimal(8,2)"),
            _column("c", "integer"),
            _column("d", "integer"),
        ],
        "shop",
        "models/t.yml",
    )
    catalog_node = _node(
        "table.core.t",
        "table",
        [
            _column("a", "string(20)", {"physical_type": "VARCHAR(20)"}),
            _column("b", "decimal(10,2)"),
            _column("c", "integer"),
            _column("d", "weird", {"physical_type": "WEIRD"}),
        ],
        None,
        None,
    )

    manifest = manifest_types.manifest_from_dict(
        _manifest("shop", {"entity.shop.t": desired_node})
    )
    catalog = manifest_types.manifest_from_dict(
        _manifest(None, {"table.core.t": catalog_node})
    )

    result = diff_engine.diff(manifest, catalog, dialect, {"entity.shop.t": {}})

    type_changes = {}
    for change in field(result, "changes"):
        if field(change, "kind") == "alter_column_type":
            col = field(change, "column")
            assert col not in type_changes, "duplicate alter_column_type for " + repr(col)
            type_changes[col] = change

    assert set(type_changes) == {"a", "b", "d"}, sorted(type_changes)

    a = type_changes["a"]
    assert field(a, "classification") == "safe"
    a_detail = field(a, "detail")
    assert a_detail["change"] == "widening"
    assert a_detail["from_type"] == "VARCHAR(20)"
    assert a_detail["to_type"] == "STRING(40)"

    b = type_changes["b"]
    assert field(b, "classification") == "destructive"
    b_detail = field(b, "detail")
    assert b_detail["change"] == "narrowing"
    assert b_detail["from_type"] == "DECIMAL(10,2)"
    assert b_detail["to_type"] == "DECIMAL(8,2)"

    d = type_changes["d"]
    assert field(d, "classification") == "destructive"
    d_detail = field(d, "detail")
    assert d_detail["change"] == "incompatible"
    assert d_detail["from_type"] == "WEIRD"
    assert d_detail["to_type"] == "INTEGER"

    for change in field(result, "changes"):
        assert field(change, "column") != "c", "unexpected change for c: " + repr(change)