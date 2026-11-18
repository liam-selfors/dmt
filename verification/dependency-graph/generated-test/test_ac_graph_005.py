# hotdocs-criterion: sha256:e37dcb8635d297d5981b48fe646ef1bd5a7d8d5f4fcd0bf119f9d8d360f90bfe
import importlib.util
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


def _load_manifest_types():
    gen = next(
        p for p in Path(dependency_graph.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(path, "manifest_types")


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


def _fk(name, ref_unique_id):
    return {
        "name": "fk_" + name + "_ref",
        "columns": ["ref_id"],
        "ref_unique_id": ref_unique_id,
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, ref=None):
    uid = "entity.s." + name
    columns = [_column("id")]
    fks = []
    if ref is not None:
        columns.append(_column("ref_id"))
        fks.append(_fk(name, ref))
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


E0 = "entity.s.e0"
E1 = "entity.s.e1"
E2 = "entity.s.e2"
E3 = "entity.s.e3"
E4 = "entity.s.e4"


@pytest.fixture
def manifest():
    mt = _load_manifest_types()
    nodes = {
        E0: _node("e0", E1),
        E1: _node("e1", E2),
        E2: _node("e2", E3),
        E3: _node("e3", E4),
        E4: _node("e4"),
    }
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


def test_up_one(manifest):
    assert list(dependency_graph.neighborhood(manifest, [E2], up=1, down=0)) == [E2, E3]


def test_up_unlimited(manifest):
    assert list(dependency_graph.neighborhood(manifest, [E2], up=None, down=0)) == [
        E2,
        E3,
        E4,
    ]


def test_down_unlimited(manifest):
    assert list(dependency_graph.neighborhood(manifest, [E2], up=0, down=None)) == [
        E0,
        E1,
        E2,
    ]


def test_zero_zero(manifest):
    assert list(dependency_graph.neighborhood(manifest, [E2], up=0, down=0)) == [E2]


def test_unknown_id_raises(manifest):
    with pytest.raises(dependency_graph.GraphError):
        dependency_graph.neighborhood(manifest, ["entity.s.zz"])