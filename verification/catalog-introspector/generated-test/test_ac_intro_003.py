# hotdocs-criterion: sha256:7ef70c1e54aa4725de8cceff5422e47a3ad6c035a84d6f3e7216bba23241c2c2
import importlib.util
import json
import sys
from pathlib import Path

import catalog_introspector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
    gen = next(
        p for p in Path(catalog_introspector.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _catalog_dict(manifest_types):
    node = {
        "unique_id": "table.main.orders",
        "resource_type": "table",
        "package": None,
        "name": "orders",
        "database": None,
        "schema": "main",
        "source_name": None,
        "description": "Order table",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "order_id",
                "type": "bigint",
                "nullable": False,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {"physical_type": "BIGINT"},
                "renamed_from": None,
            },
            {
                "name": "status",
                "type": "string(20)",
                "nullable": True,
                "default": None,
                "identity": False,
                "description": "order status",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {"physical_type": "VARCHAR(20)"},
                "renamed_from": None,
            },
        ],
        "primary_key": {
            "name": "pk_orders",
            "columns": ["order_id"],
            "enforcement": "auto",
        },
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }
    return {
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.main.orders": node},
    }


def test_write_catalog_writes_catalog_json_readable_by_manifest_types(tmp_path):
    manifest_types = _load_manifest_types()
    catalog = manifest_types.manifest_from_dict(_catalog_dict(manifest_types))
    expected_dict = manifest_types.manifest_to_dict(catalog)

    target_dir = tmp_path / "target"
    target_dir.mkdir()

    result = catalog_introspector.write_catalog(catalog, str(target_dir))
    assert result is None

    out = target_dir / "catalog.json"
    assert out.is_file()

    # The file is valid JSON in manifest shape.
    with open(out, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    assert raw["project_name"] is None
    assert "table.main.orders" in raw["nodes"]

    loaded = manifest_types.read_manifest(str(out))
    assert manifest_types.manifest_to_dict(loaded) == expected_dict
    assert loaded == catalog

    nodes = field(loaded, "nodes")
    assert list(nodes.keys()) == ["table.main.orders"]
    node = nodes["table.main.orders"]
    assert field(node, "resource_type") == "table"
    assert field(node, "name") == "orders"
    assert [field(c, "name") for c in field(node, "columns")] == ["order_id", "status"]