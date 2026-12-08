# hotdocs-criterion: sha256:817e88ae728805bb53aae99e1e7d540cf80672f9390aceed255294876cdacc1b
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_snowflake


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
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
    )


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


def _node_dict(unique_id, name, *, primary_key=None, unique_keys=None,
               foreign_keys=None, checks=None, columns=None):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns or [],
        "primary_key": primary_key,
        "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [],
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _column(name, type_text, nullable=True):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _build_node():
    manifest_types = _load_dependency("manifest-types")
    parent = _node_dict(
        "entity.shop.p",
        "p",
        columns=[_column("id", "bigint", nullable=False)],
        primary_key={"name": "pk_p", "columns": ["id"], "enforcement": "auto"},
    )
    t = _node_dict(
        "entity.shop.t",
        "t",
        columns=[
            _column("id", "bigint", nullable=False),
            _column("a", "string"),
            _column("p_id", "bigint"),
            _column("amount", "integer"),
        ],
        primary_key={"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_t_a", "columns": ["a"], "enforcement": "auto"}],
        foreign_keys=[{
            "name": "fk_t_p",
            "columns": ["p_id"],
            "ref_unique_id": "entity.shop.p",
            "referenced_columns": ["id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
        checks=[{"name": "ck_t_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    manifest = manifest_types.manifest_from_dict({
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "snowflake",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.p": parent, "entity.shop.t": t},
    })
    return field(manifest, "nodes")["entity.shop.t"]


def test_ac_snow_001_auto_modes_resolve_and_variant_rejected():
    d = dialect_snowflake.dialect()
    dialect_core = _load_dependency("dialect-core")

    node = _build_node()
    resolved = dialect_core.resolve_enforcement(node, field(d, "capabilities"))

    modes = field(resolved, "modes")
    assert modes["pk_t"] == "informational"
    assert modes["uq_t_a"] == "informational"
    assert modes["fk_t_p"] == "informational"
    assert modes["ck_t_1"] == "test"

    with pytest.raises(ValueError):
        dialect_snowflake.dialect("x")