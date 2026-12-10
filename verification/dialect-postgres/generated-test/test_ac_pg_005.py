# hotdocs-criterion: sha256:23e9ec9995f13555efce69b141fe82d198a17440847c0f870960f2f8e4f3c31a
import importlib.util
import os
import sys
from pathlib import Path

import dialect_postgres


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen"
    )


def _load_manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _build_node_and_column():
    mt = _load_manifest_types()
    column = {
        "name": "amount",
        "type": "decimal(12,2)",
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
    node = {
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
        "columns": [column],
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
            "metadata": {
                "dmt_schema_version": 1,
                "dmt_version": "0.1.0",
                "generated_at": "2026-11-16T10:00:00Z",
                "invocation_id": "test-invocation",
            },
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "postgres",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.shop.t": node},
        }
    )
    nodes = manifest["nodes"] if isinstance(manifest, dict) else getattr(manifest, "nodes")
    n = nodes["entity.shop.t"]
    cols = n["columns"] if isinstance(n, dict) else getattr(n, "columns")
    return manifest, n, cols[0]


def test_ac_pg_005_alter_column_type_uses_using_cast():
    manifest, n, c = _build_node_and_column()
    d = dialect_postgres.dialect()
    d.bind(manifest)
    result = d.alter_column_type(n, c)
    assert list(result) == [
        "ALTER TABLE core.t ALTER COLUMN amount TYPE DECIMAL(12,2) USING amount::DECIMAL(12,2)"
    ]