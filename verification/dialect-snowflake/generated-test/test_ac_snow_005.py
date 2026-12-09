# hotdocs-criterion: sha256:472d437ac1830bf7755901c6702379862f6549591dc7003075eae122382f3bb0
"""AC-SNOW-005: Snowflake physical options render in create_table and are validated."""

import importlib.util
import os
import sys
from pathlib import Path

import dialect_snowflake


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _node():
    mt = _load_manifest_types()
    node_dict = {
        "unique_id": "entity.core.t",
        "resource_type": "entity",
        "package": "core",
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
        "physical": {
            "snowflake": {
                "transient": True,
                "cluster_by": ["id"],
                "data_retention_time_in_days": 1,
                "change_tracking": True,
            }
        },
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
        "project_name": "core",
        "target_name": "dev",
        "adapter_type": "snowflake",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.core.t": node_dict},
    }
    manifest = mt.manifest_from_dict(manifest_dict)
    nodes = field(manifest, "nodes")
    return manifest, nodes["entity.core.t"]


def test_ac_snow_005_create_table_renders_physical_options():
    manifest, node = _node()
    d = dialect_snowflake.dialect()
    d.bind(manifest)
    statements = d.create_table(node, {})
    assert isinstance(statements, list)
    creates = [s for s in statements if s.startswith("CREATE TRANSIENT TABLE core.t (")]
    assert len(creates) == 1, statements
    stmt = creates[0]
    assert stmt.startswith("CREATE TRANSIENT TABLE core.t ("), stmt
    assert stmt.endswith(
        ") CLUSTER BY (id) DATA_RETENTION_TIME_IN_DAYS = 1 CHANGE_TRACKING = TRUE"
    ), stmt


def test_ac_snow_005_validate_physical_reports_four_messages():
    d = dialect_snowflake.dialect()
    options = {
        "cluster_by": [],
        "data_retention_time_in_days": 91,
        "transient": "y",
        "zorder": 1,
    }
    messages = list(d.validate_physical(options))
    assert len(messages) == 4, messages
    keys = ["cluster_by", "data_retention_time_in_days", "transient", "zorder"]
    for key in keys:
        naming = [m for m in messages if key in m]
        assert len(naming) == 1, (key, messages)
    for m in messages:
        named = [k for k in keys if k in m]
        assert len(named) == 1, (m, messages)