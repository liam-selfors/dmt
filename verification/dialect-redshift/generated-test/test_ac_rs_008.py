# hotdocs-criterion: sha256:0ffcb1ac4850f691a3d3ed11e1b6c5bd2b9664bb620aab2eebd12bf7474acb47
"""AC-RS-008: alter_column_type raises UnsupportedOperation for any change
that is not VARCHAR -> VARCHAR, and when the old column is unknown."""

import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_redshift


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dialect_redshift.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _orders_node():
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
                "name": "note",
                "type": "string(40)",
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
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }
    manifest = mt.manifest_from_dict(
        {
            "metadata": {
                "dmt_schema_version": 1,
                "dmt_version": "0.1.0",
                "generated_at": "2026-11-16T10:00:00Z",
                "invocation_id": "test",
            },
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "redshift",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.shop.orders": node},
        }
    )
    nodes = field(manifest, "nodes")
    return manifest, nodes["entity.shop.orders"]


def _with_type(column, type_text):
    if isinstance(column, dict):
        c = dict(column)
        c["type"] = type_text
        return c
    return dataclasses.replace(column, type=type_text)


def _assert_unsupported(callable_):
    with pytest.raises(ValueError) as info:
        callable_()
    names = [cls.__name__ for cls in type(info.value).__mro__]
    assert "UnsupportedOperation" in names, (
        "expected UnsupportedOperation, got " + repr(type(info.value))
    )


def test_ac_rs_008_alter_column_type_unsupported_changes():
    d = dialect_redshift.dialect()
    manifest, o = _orders_node()
    if hasattr(d, "bind"):
        d.bind(manifest)

    base_col = field(o, "columns")[0]
    note_str40 = _with_type(base_col, "string(40)")
    note_bigint = _with_type(base_col, "bigint")
    note_str20 = _with_type(base_col, "string(20)")

    # string(40) with old bigint: not VARCHAR -> VARCHAR
    _assert_unsupported(lambda: d.alter_column_type(o, note_str40, old=note_bigint))

    # bigint with old string(20): not VARCHAR -> VARCHAR
    _assert_unsupported(lambda: d.alter_column_type(o, note_bigint, old=note_str20))

    # string(40) with no old column: unknown old type
    _assert_unsupported(lambda: d.alter_column_type(o, note_str40))