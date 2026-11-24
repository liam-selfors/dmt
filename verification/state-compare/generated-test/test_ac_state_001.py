# hotdocs-criterion: sha256:042a2e1c4d5eef4e84af876f5379162b1ba869f6d71be89950f30c5ee2d489b0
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


def _manifest_types():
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
        "nullable": True,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, description="", path=None):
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
        "columns": [_column("id", description)],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path or ("models/" + name + ".yml"),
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


def test_ac_state_001_compare_partitions_ids():
    mt = _manifest_types()

    prev_a = _node("a", description="col a")
    prev_b = _node("b", description="original description")
    prev_c = _node("c")

    cur_a = copy.deepcopy(prev_a)
    cur_b = copy.deepcopy(prev_b)
    cur_b["columns"][0]["description"] = "changed description"
    cur_b["original_file_path"] = "models/moved/b.yml"
    cur_d = _node("d")

    previous = mt.manifest_from_dict(_manifest_dict(mt, [prev_a, prev_b, prev_c]))
    current = mt.manifest_from_dict(_manifest_dict(mt, [cur_a, cur_b, cur_d]))

    diff = state_compare.compare(current, previous)

    assert tuple(field(diff, "new")) == ("entity.s.d",)
    assert tuple(field(diff, "modified")) == ("entity.s.b",)
    assert tuple(field(diff, "removed")) == ("entity.s.c",)
    assert tuple(field(diff, "unchanged")) == ("entity.s.a",)