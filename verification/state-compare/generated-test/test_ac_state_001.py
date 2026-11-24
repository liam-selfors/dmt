# hotdocs-criterion: sha256:0901d2fdf598e30bfb1a92e61d2c4610ce503df89ab5fbe1bfc9956fd376937d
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
    gen = next(p for p in Path(state_compare.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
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
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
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


def test_ac_state_001_compare_partitions_nodes():
    mt = _load_manifest_types()

    prev_a = _node("a", [_column("id", "the id")], "models/a.yml")
    prev_b = _node("b", [_column("id", "old description")], "models/b.yml")
    prev_c = _node("c", [_column("id", "")], "models/c.yml")

    cur_a = _node("a", [_column("id", "the id")], "models/a.yml")
    cur_b = _node("b", [_column("id", "new description")], "models/moved/b.yml")
    cur_d = _node("d", [_column("id", "")], "models/d.yml")

    previous = mt.manifest_from_dict(_manifest_dict(mt, [prev_a, prev_b, prev_c]))
    current = mt.manifest_from_dict(_manifest_dict(mt, [cur_a, cur_b, cur_d]))

    diff = state_compare.compare(current, previous)

    assert tuple(field(diff, "new")) == ("entity.s.d",)
    assert tuple(field(diff, "modified")) == ("entity.s.b",)
    assert tuple(field(diff, "removed")) == ("entity.s.c",)
    assert tuple(field(diff, "unchanged")) == ("entity.s.a",)