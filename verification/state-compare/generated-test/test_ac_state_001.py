import copy
import importlib.util
import os
import sys

import state_compare


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = os.path.dirname(os.path.abspath(state_compare.__file__))
    cur = here
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            raise RuntimeError("no 'gen' directory above state_compare")
        cur = parent


def _load_manifest_types():
    root = _tool_root()
    base = os.path.join(root, "gen", "manifest-types")
    flat = os.path.join(base, "manifest_types.py")
    pkg = os.path.join(base, "manifest_types", "__init__.py")
    module_name = "manifest_types"
    if os.path.isfile(flat):
        spec = importlib.util.spec_from_file_location(module_name, flat)
    elif os.path.isfile(pkg):
        spec = importlib.util.spec_from_file_location(
            module_name, pkg,
            submodule_search_locations=[os.path.dirname(pkg)],
        )
    else:
        raise RuntimeError("manifest-types not found under tool root")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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


def _node(name, columns, path=None):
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
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path or ("models/%s.yml" % name),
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


def test_ac_state_001_compare_classifies_new_modified_removed_unchanged():
    mt = _load_manifest_types()

    a = _node("a", [_column("id", "the a id")])
    b = _node("b", [_column("id", "the b id"), _column("x", "old desc")])
    c = _node("c", [_column("id")])

    previous_dict = _manifest_dict(mt, [a, b, c])

    a2 = copy.deepcopy(a)
    b2 = copy.deepcopy(b)
    b2["columns"][1]["description"] = "new desc"
    b2["original_file_path"] = "models/moved/b.yml"
    d = _node("d", [_column("id")])

    current_dict = _manifest_dict(mt, [a2, b2, d])

    previous = mt.manifest_from_dict(copy.deepcopy(previous_dict))
    current = mt.manifest_from_dict(copy.deepcopy(current_dict))

    diff = state_compare.compare(current, previous)

    assert tuple(field(diff, "new")) == ("entity.s.d",)
    assert tuple(field(diff, "modified")) == ("entity.s.b",)
    assert tuple(field(diff, "removed")) == ("entity.s.c",)
    assert tuple(field(diff, "unchanged")) == ("entity.s.a",)