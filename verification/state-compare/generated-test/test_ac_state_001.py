# hotdocs-criterion: sha256:051ca3310b19909d74f43bab0edfab5226520a8c575275cdba81ac0a6be1b730
"""AC-STATE-001: compare classifies nodes into new, modified, removed, unchanged.

Covers: R-STATE-001
"""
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
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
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


def _node(name, column_description="", original_file_path=None):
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
        "columns": [_column("id", column_description)],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path or ("models/" + name + ".yml"),
    }


def _manifest_dict(mt, nodes):
    return {
        "metadata": mt.new_metadata(),
        "project_name": "s",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def test_ac_state_001_compare_classifies_nodes():
    mt = _load_manifest_types()

    a_prev = _node("a", column_description="identifier")
    b_prev = _node("b", column_description="original description")
    c_prev = _node("c", column_description="identifier")

    a_cur = copy.deepcopy(a_prev)
    b_cur = _node(
        "b",
        column_description="changed description",
        original_file_path="models/moved/b.yml",
    )
    d_cur = _node("d", column_description="identifier")

    previous = mt.manifest_from_dict(_manifest_dict(mt, [a_prev, b_prev, c_prev]))
    current = mt.manifest_from_dict(_manifest_dict(mt, [a_cur, b_cur, d_cur]))

    diff = state_compare.compare(current, previous)

    assert tuple(field(diff, "new")) == ("entity.s.d",)
    assert tuple(field(diff, "modified")) == ("entity.s.b",)
    assert tuple(field(diff, "removed")) == ("entity.s.c",)
    assert tuple(field(diff, "unchanged")) == ("entity.s.a",)

    assert field(diff, "new") == ("entity.s.d",)
    assert field(diff, "modified") == ("entity.s.b",)
    assert field(diff, "removed") == ("entity.s.c",)
    assert field(diff, "unchanged") == ("entity.s.a",)