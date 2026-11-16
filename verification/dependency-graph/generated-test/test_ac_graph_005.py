import dependency_graph

import importlib.util
import sys
from pathlib import Path

import pytest


def _tool_root():
    here = Path(dependency_graph.__file__).resolve()
    for parent in here.parents:
        if parent.name == "gen":
            return parent.parent
    raise RuntimeError("no gen directory above dependency_graph")


def _load_manifest_types():
    root = _tool_root()
    base = root / "gen" / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    name = "manifest_types_ac_graph_005"
    if flat.exists():
        spec = importlib.util.spec_from_file_location(name, str(flat))
    elif pkg.exists():
        spec = importlib.util.spec_from_file_location(
            name, str(pkg), submodule_search_locations=[str(pkg.parent)]
        )
    else:
        raise RuntimeError("manifest-types not found")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _uid(n):
    return "entity.s." + n


def _node_dict(name, refs):
    fks = []
    for r in refs:
        fks.append(
            {
                "name": "fk_%s_%s" % (name, r),
                "columns": [r + "_id"],
                "ref_unique_id": _uid(r),
                "referenced_columns": ["id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        )
    columns = [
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
    ]
    for r in refs:
        columns.append(
            {
                "name": r + "_id",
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
        )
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
        "columns": columns,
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


@pytest.fixture
def manifest():
    mt = _load_manifest_types()
    spec = {"e0": ["e1"], "e1": ["e2"], "e2": ["e3"], "e3": ["e4"], "e4": []}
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
        "nodes": {_uid(n): _node_dict(n, refs) for n, refs in spec.items()},
    }
    return mt.manifest_from_dict(d)


def test_neighborhood_up_one(manifest):
    result = dependency_graph.neighborhood(manifest, [_uid("e2")], up=1, down=0)
    assert list(result) == [_uid("e2"), _uid("e3")]


def test_neighborhood_up_unlimited(manifest):
    result = dependency_graph.neighborhood(manifest, [_uid("e2")], up=None, down=0)
    assert list(result) == [_uid("e2"), _uid("e3"), _uid("e4")]


def test_neighborhood_down_unlimited(manifest):
    result = dependency_graph.neighborhood(manifest, [_uid("e2")], up=0, down=None)
    assert list(result) == [_uid("e0"), _uid("e1"), _uid("e2")]


def test_neighborhood_zero(manifest):
    result = dependency_graph.neighborhood(manifest, [_uid("e2")], up=0, down=0)
    assert list(result) == [_uid("e2")]


def test_neighborhood_unknown_id_raises(manifest):
    with pytest.raises(dependency_graph.GraphError):
        dependency_graph.neighborhood(manifest, ["entity.s.zz"])
    assert issubclass(dependency_graph.GraphError, ValueError)