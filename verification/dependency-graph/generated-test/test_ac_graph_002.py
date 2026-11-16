import dependency_graph

import importlib.util
import os
import sys


def _tool_root():
    path = os.path.abspath(dependency_graph.__file__)
    d = os.path.dirname(path)
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            raise RuntimeError("no gen directory above dependency_graph")
        d = parent


def _load(slug):
    module_name = slug.replace("-", "_")
    base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, module_name + ".py")
    pkg = os.path.join(base, module_name, "__init__.py")
    path = flat if os.path.exists(flat) else pkg
    if module_name in sys.modules:
        existing = sys.modules[module_name]
        if os.path.abspath(getattr(existing, "__file__", "") or "") == os.path.abspath(path):
            return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def _node(unique_id, resource_type, name, refs, source_name=None):
    fks = [_fk("fk_%s_%d" % (name, i), r) for i, r in enumerate(refs)]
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
        "columns": [_column("id"), _column("ref_id")],
        "primary_key": {"name": "pk_" + name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": fks,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/%s.yml" % name,
    }


def test_deploy_order_topological_with_smallest_id_tiebreak():
    manifest_types = _load("manifest-types")
    nodes = {
        "entity.s.a": _node("entity.s.a", "entity", "a", ["entity.s.c"]),
        "entity.s.b": _node("entity.s.b", "entity", "b", []),
        "entity.s.c": _node("entity.s.c", "entity", "c", ["source.s.erp.t"]),
        "entity.s.d": _node("entity.s.d", "entity", "d", ["entity.s.a", "entity.s.b"]),
        "source.s.erp.t": _node("source.s.erp.t", "source", "t", [], source_name="erp"),
    }
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "s",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    m = manifest_types.manifest_from_dict(d)

    result = dependency_graph.deploy_order(m)

    assert list(result) == ["entity.s.b", "entity.s.c", "entity.s.a", "entity.s.d"]