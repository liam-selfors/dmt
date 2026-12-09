# hotdocs-criterion: sha256:e3e748057c266d90600976acb260d9dd30db1f56a89f070637117f106815794f
import importlib.util
import os
import sys
from pathlib import Path

import dialect_redshift


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dialect_redshift.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_text):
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
        "meta": {},
        "renamed_from": None,
    }


def _build_manifest():
    mt = _manifest_types()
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
        "columns": [_column("id", "bigint"), _column("d", "date")],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {
            "redshift": {
                "diststyle": "key",
                "distkey": "id",
                "sortkey": ["d", "id"],
                "backup": False,
            }
        },
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/t.yml",
    }
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "redshift",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": node},
    }
    manifest = mt.manifest_from_dict(d)
    nodes = field(manifest, "nodes")
    return manifest, nodes["entity.shop.t"]


def test_create_table_renders_redshift_table_options():
    manifest, node = _build_manifest()
    dia = dialect_redshift.dialect()
    dia.bind(manifest)
    statements = dia.create_table(node, {})
    assert isinstance(statements, list)
    assert statements
    create = statements[0]
    assert create.startswith("CREATE TABLE ")
    assert create.endswith(
        ") DISTSTYLE KEY DISTKEY (id) COMPOUND SORTKEY (d, id) BACKUP NO"
    ), create


def test_validate_physical_accepts_valid_options():
    dia = dialect_redshift.dialect()
    valid = {"diststyle": "key", "distkey": "id", "sortkey": ["d", "id"], "backup": False}
    assert list(dia.validate_physical(valid)) == []


def test_validate_physical_distkey_with_other_diststyle():
    dia = dialect_redshift.dialect()
    messages = list(dia.validate_physical({"diststyle": "even", "distkey": "id"}))
    assert len(messages) == 1, messages
    assert messages[0] == "distkey requires diststyle key"


def test_validate_physical_bad_sortkey_style():
    dia = dialect_redshift.dialect()
    messages = list(dia.validate_physical({"sortkey_style": "zigzag"}))
    assert len(messages) == 1, messages
    assert messages[0].startswith("sortkey_style must be "), messages


def test_validate_physical_unknown_option():
    dia = dialect_redshift.dialect()
    messages = list(dia.validate_physical({"colour": 1}))
    assert len(messages) == 1, messages
    assert messages[0] == "unknown physical option colour"