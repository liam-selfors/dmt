import dependency_graph

import importlib.util
import os
import sys


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = os.path.dirname(os.path.abspath(dependency_graph.__file__))
    cur = here
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            raise RuntimeError("no 'gen' directory above module under test")
        cur = parent


def _load_manifest_types():
    root = _tool_root()
    base = os.path.join(root, "gen", "manifest-types")
    flat = os.path.join(base, "manifest_types.py")
    pkg = os.path.join(base, "manifest_types", "__init__.py")
    path = flat if os.path.exists(flat) else pkg
    module_name = "manifest_types"
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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


def _col(name):
    return {
        "name": name, "type": "bigint", "nullable": False, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(unique_id, resource_type, name, foreign_keys, source_name=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": "s",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": source_name,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_col("id"), _col("ref_id")],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/%s.yml" % name,
    }


def _manifest():
    mt = _load_manifest_types()
    nodes = {
        "entity.s.a": _node("entity.s.a", "entity", "a",
                            [_fk("fk_a_c", "entity.s.c")]),
        "entity.s.b": _node("entity.s.b", "entity", "b", []),
        "entity.s.c": _node("entity.s.c", "entity", "c",
                            [_fk("fk_c_t", "source.s.erp.t")]),
        "entity.s.d": _node("entity.s.d", "entity", "d",
                            [_fk("fk_d_a", "entity.s.a"),
                             _fk("fk_d_b", "entity.s.b")]),
        "source.s.erp.t": _node("source.s.erp.t", "source", "t", [],
                                source_name="erp"),
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "s",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


def _uid(item):
    if isinstance(item, str):
        return item
    return field(item, "unique_id")


def test_deploy_order_returns_entities_in_dependency_then_id_order():
    m = _manifest()
    result = dependency_graph.deploy_order(m)
    ids = [_uid(x) for x in result]
    assert ids == ["entity.s.b", "entity.s.c", "entity.s.a", "entity.s.d"]