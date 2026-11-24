# hotdocs-criterion: sha256:820317d46ab03d13196134b544ed266ddf3532e8dac3cfde7c3701652e104551
import importlib.util
import sys
from pathlib import Path

import dependency_graph


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(dependency_graph.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _fk(name, ref):
    return {
        "name": name,
        "columns": ["ref_id"],
        "ref_unique_id": ref,
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _column(name):
    return {
        "name": name,
        "type": "bigint",
        "nullable": False,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, refs):
    uid = "entity.s." + name
    return {
        "unique_id": uid,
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
        "columns": [_column("id"), _column("ref_id")],
        "primary_key": {"name": "pk_" + name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [_fk("fk_" + name + "_" + r, "entity.s." + r) for r in refs],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _uid(item):
    if isinstance(item, str):
        return item
    return field(item, "unique_id")


def test_ac_graph_003_cycle_placed_consecutively_after_external_refs():
    mt = _manifest_types()
    nodes = {}
    for name, refs in [
        ("x", ["y", "z"]),
        ("y", ["x"]),
        ("z", []),
        ("w", ["x"]),
        ("v", ["v"]),
    ]:
        n = _node(name, refs)
        nodes[n["unique_id"]] = n
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "s",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    manifest = mt.manifest_from_dict(d)

    order = dependency_graph.deploy_order(manifest)
    dependency_graph.cyclic_foreign_keys(manifest)

    assert [_uid(i) for i in order] == [
        "entity.s.v",
        "entity.s.z",
        "entity.s.x",
        "entity.s.y",
        "entity.s.w",
    ]