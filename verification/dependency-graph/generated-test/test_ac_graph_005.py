# hotdocs-criterion: sha256:e18ccd0cdd801636097e6b627a06100f61d3977a308139689dac17e58abc2529
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dependency_graph


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(
        p for p in Path(dependency_graph.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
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


def _node(name, ref=None):
    unique_id = "entity.s." + name
    fks = []
    columns = [_column("id")]
    if ref is not None:
        columns.append(_column("ref_id"))
        fks.append(_fk("fk_" + name + "_ref", ref))
    return {
        "unique_id": unique_id,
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
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    mt = _manifest_types()
    nodes = {
        "entity.s.e0": _node("e0", "entity.s.e1"),
        "entity.s.e1": _node("e1", "entity.s.e2"),
        "entity.s.e2": _node("e2", "entity.s.e3"),
        "entity.s.e3": _node("e3", "entity.s.e4"),
        "entity.s.e4": _node("e4"),
    }
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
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


def test_ac_graph_005_neighborhood():
    m = _manifest()
    e0, e1, e2, e3, e4 = ("entity.s.e" + str(i) for i in range(5))

    assert list(dependency_graph.neighborhood(m, [e2], up=1, down=0)) == [e2, e3]
    assert list(dependency_graph.neighborhood(m, [e2], up=None, down=0)) == [e2, e3, e4]
    assert list(dependency_graph.neighborhood(m, [e2], up=0, down=None)) == [e0, e1, e2]
    assert list(dependency_graph.neighborhood(m, [e2], up=0, down=0)) == [e2]

    with pytest.raises(dependency_graph.GraphError):
        dependency_graph.neighborhood(m, ["entity.s.zz"])