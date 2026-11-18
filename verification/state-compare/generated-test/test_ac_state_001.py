# hotdocs-criterion: sha256:7b32543a76c421232f9bad50257e61d522b61046a467ba5213c48a937da8b71f
import copy
import importlib.util
import sys
from pathlib import Path

import state_compare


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
        p for p in Path(state_compare.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _column(name, description=""):
    return {
        "name": name,
        "type": "bigint",
        "nullable": False,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, columns, original_file_path):
    return {
        "unique_id": "entity.s." + name,
        "resource_type": "entity",
        "package": "s",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": {
            "name": "pk_" + name,
            "columns": ["id"],
            "enforcement": "auto",
        },
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest(nodes):
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "s",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def test_compare_classifies_new_modified_removed_unchanged():
    mt = _load_manifest_types()

    node_a = _node("a", [_column("id"), _column("x", "an x")], "models/a.yml")
    node_b = _node("b", [_column("id"), _column("y", "old desc")], "models/b.yml")
    node_c = _node("c", [_column("id")], "models/c.yml")

    cur_a = copy.deepcopy(node_a)
    cur_b = copy.deepcopy(node_b)
    cur_b["columns"][1]["description"] = "new desc"
    cur_b["original_file_path"] = "models/moved/b.yml"
    node_d = _node("d", [_column("id")], "models/d.yml")

    previous = mt.manifest_from_dict(_manifest([node_a, node_b, node_c]))
    current = mt.manifest_from_dict(_manifest([cur_a, cur_b, node_d]))

    diff = state_compare.compare(current, previous)

    assert tuple(field(diff, "new")) == ("entity.s.d",)
    assert tuple(field(diff, "modified")) == ("entity.s.b",)
    assert tuple(field(diff, "removed")) == ("entity.s.c",)
    assert tuple(field(diff, "unchanged")) == ("entity.s.a",)