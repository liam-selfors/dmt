import dependency_graph

import importlib.util
import os
import sys


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = os.path.abspath(dependency_graph.__file__)
    d = os.path.dirname(here)
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            raise RuntimeError("no 'gen' directory above dependency_graph module")
        d = parent


def _load_manifest_types():
    root = _tool_root()
    base = os.path.join(root, "gen", "manifest-types")
    candidates = [
        os.path.join(base, "manifest_types.py"),
        os.path.join(base, "manifest_types", "__init__.py"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            module_name = "manifest_types"
            if module_name in sys.modules:
                return sys.modules[module_name]
            spec = importlib.util.spec_from_file_location(module_name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
            return module
    raise RuntimeError("manifest-types module not found under %s" % base)


def _fk(name, target):
    return {
        "name": name,
        "columns": ["id"],
        "ref_unique_id": target,
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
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
        "columns": [
            {
                "name": "id",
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
        ],
        "primary_key": {"name": "pk_" + name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [
            _fk("fk_%s_%d" % (name, i), "entity.s." + r) for i, r in enumerate(refs)
        ],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/%s.yml" % name,
    }


def _manifest():
    mt = _load_manifest_types()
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
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


def _as_id(item):
    if isinstance(item, str):
        return item
    return field(item, "unique_id")


def test_ac_graph_003_cycle_placed_consecutively_in_unique_id_order():
    manifest = _manifest()

    order = dependency_graph.deploy_order(manifest)
    # The When clause calls both; cyclic_foreign_keys must not fail.
    dependency_graph.cyclic_foreign_keys(manifest)

    assert [_as_id(i) for i in order] == [
        "entity.s.v",
        "entity.s.z",
        "entity.s.x",
        "entity.s.y",
        "entity.s.w",
    ]