import importlib.util
import os
import sys

import pytest

import dependency_graph


def _tool_root():
    here = os.path.dirname(os.path.abspath(dependency_graph.__file__))
    cur = here
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return None


def _load_manifest_types():
    root = _tool_root()
    assert root is not None, "could not locate tool root above dependency_graph"
    base = os.path.join(root, "gen", "manifest-types")
    flat = os.path.join(base, "manifest_types.py")
    pkg = os.path.join(base, "manifest_types", "__init__.py")
    path = flat if os.path.isfile(flat) else pkg
    assert os.path.isfile(path), "manifest-types module not found at %s" % base
    module_name = "manifest_types"
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _uid(n):
    return "entity.s.%s" % n


def _fk(name, ref):
    return {
        "name": name,
        "columns": ["id"],
        "ref_unique_id": ref,
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, refs):
    return {
        "unique_id": _uid(name),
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
        "primary_key": {"name": "pk_%s" % name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [_fk("fk_%s_%s" % (name, r), _uid(r)) for r in refs],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/%s.yml" % name,
    }


@pytest.fixture
def manifest():
    mt = _load_manifest_types()
    nodes = {
        _uid("e0"): _node("e0", ["e1"]),
        _uid("e1"): _node("e1", ["e2"]),
        _uid("e2"): _node("e2", ["e3"]),
        _uid("e3"): _node("e3", ["e4"]),
        _uid("e4"): _node("e4", []),
    }
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "s",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


def test_neighborhood_up_down_and_unknown(manifest):
    e0, e1, e2, e3, e4 = (_uid("e%d" % i) for i in range(5))

    assert list(dependency_graph.neighborhood(manifest, [e2], up=1, down=0)) == [e2, e3]
    assert list(dependency_graph.neighborhood(manifest, [e2], up=None, down=0)) == [e2, e3, e4]
    assert list(dependency_graph.neighborhood(manifest, [e2], up=0, down=None)) == [e0, e1, e2]
    assert list(dependency_graph.neighborhood(manifest, [e2], up=0, down=0)) == [e2]

    with pytest.raises(dependency_graph.GraphError):
        dependency_graph.neighborhood(manifest, ["entity.s.zz"])