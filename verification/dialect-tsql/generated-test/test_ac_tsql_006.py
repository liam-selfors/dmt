# hotdocs-criterion: sha256:895b7f205cae848d5362949705e4c9e73ae49635e3e82d1a80fc389de228aef2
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen")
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


def _node():
    mt = _manifest_types()
    node_dict = {
        "unique_id": "entity.shop.t",
        "resource_type": "entity",
        "package": "shop",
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
            {
                "name": "id",
                "type": "bigint",
                "nullable": True,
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
        "physical": {"synapse": {"distribution": "hash", "distribution_column": "id"}},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/t.yml",
    }
    manifest_dict = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "synapse",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": node_dict},
    }
    manifest = mt.manifest_from_dict(manifest_dict)
    return manifest, field(manifest, "nodes")["entity.shop.t"]


def test_synapse_create_table_with_physical_and_validate_physical():
    d = dialect_tsql.dialect("synapse")
    manifest, node = _node()
    d.bind(manifest)

    stmts = d.create_table(node, {})
    assert isinstance(stmts, list) and stmts
    create = stmts[0]
    assert create.startswith("CREATE TABLE")
    assert create.endswith(") WITH (DISTRIBUTION = HASH(id), CLUSTERED COLUMNSTORE INDEX)"), create

    msgs_dist = d.validate_physical({"distribution": "hash"})
    assert any("distribution_column" in m for m in msgs_dist), msgs_dist
    assert "distribution_column is required for hash distribution" in msgs_dist

    msgs_index = d.validate_physical({"index": "bitmap"})
    assert msgs_index, msgs_index
    assert any("index" in m for m in msgs_index), msgs_index
    assert any(m.startswith("index must be ") for m in msgs_index), msgs_index

    msgs_comp = d.validate_physical({"data_compression": "page"})
    assert "unknown physical option data_compression" in msgs_comp, msgs_comp

    assert d.validate_physical({"distribution": "hash", "distribution_column": "id"}) == []