# hotdocs-criterion: sha256:fd3ca16d6a495e37c245b14ec5a13dae8f26ccac43939f9866cadeceea926e8c
import importlib.util
import sys
from pathlib import Path

import dialect_tsql


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _node_with_physical(physical):
    mt = _manifest_types()
    node = {
        "unique_id": "entity.shop.orders",
        "resource_type": "entity",
        "package": "shop",
        "name": "orders",
        "database": None,
        "schema": "core",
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
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            }
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": physical,
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }
    manifest = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "sqlserver",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": node},
    }
    m = mt.manifest_from_dict(manifest)
    nodes = m["nodes"] if isinstance(m, dict) else getattr(m, "nodes")
    return nodes["entity.shop.orders"]


def test_ac_tsql_012_validate_physical_synapse():
    d = dialect_tsql.dialect("synapse")
    assert list(d.validate_physical({"distribution": "hash"})) == [
        "distribution_column is required for hash distribution"
    ]
    assert list(
        d.validate_physical({"distribution": "hash", "distribution_column": "id"})
    ) == []


def test_ac_tsql_012_validate_physical_sqlserver():
    d = dialect_tsql.dialect("sqlserver")
    assert list(d.validate_physical({"distribution": "hash"})) == [
        "unknown physical option distribution"
    ]
    assert list(d.validate_physical({"data_compression": "row"})) == []


def test_ac_tsql_012_table_options_per_variant():
    physical = {
        "sqlserver": {"data_compression": "page"},
        "synapse": {"distribution": "replicate"},
    }
    node = _node_with_physical(physical)
    sqlserver = dialect_tsql.dialect("sqlserver")
    synapse = dialect_tsql.dialect("synapse")
    assert sqlserver.table_options(node) == " WITH (DATA_COMPRESSION = PAGE)"
    assert synapse.table_options(node) == (
        " WITH (DISTRIBUTION = REPLICATE, CLUSTERED COLUMNSTORE INDEX)"
    )