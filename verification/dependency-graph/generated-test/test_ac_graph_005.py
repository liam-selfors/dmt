# hotdocs-criterion: sha256:bb9b2a3769d1627b802c5bb52e6c659be69dc68b268604c7e00147a6a3a7711d
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import dependency_graph


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    seen = []
    here = Path(dependency_graph.__file__).resolve()
    for p in [here] + list(here.parents):
        if p.name == "gen":
            seen.append(p)
        seen.append(p / "gen")
    cwd = Path(os.getcwd()).resolve()
    for p in [cwd] + list(cwd.parents):
        if p.name == "gen":
            seen.append(p)
        seen.append(p / "gen")
    out = []
    for p in seen:
        if p not in out:
            out.append(p)
    return out


def _find_manifest_types_path():
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        if flat.is_file():
            return flat
        pkg = base / "manifest_types" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _load_manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "manifest_from_dict"):
        return existing
    path = _find_manifest_types_path()
    if path is None:
        return None
    try:
        return load_module(str(path), "manifest_types")
    except Exception:
        return None


def _to_namespace(value):
    if isinstance(value, dict):
        return SimpleNamespace(**{k: _to_namespace(v) for k, v in value.items()})
    if isinstance(value, list):
        return [_to_namespace(v) for v in value]
    return value


def _column(name):
    return {
        "name": name, "type": "bigint", "nullable": False, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, refs):
    uid = "entity.s." + name
    fks = []
    for r in refs:
        fks.append({
            "name": "fk_" + name + "_" + r,
            "columns": [r + "_id"],
            "ref_unique_id": "entity.s." + r,
            "referenced_columns": ["id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        })
    columns = [_column("id")]
    for r in refs:
        columns.append(_column(r + "_id"))
    return uid, {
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


def _manifest_dict():
    nodes = {}
    for name, refs in [
        ("e0", ["e1"]),
        ("e1", ["e2"]),
        ("e2", ["e3"]),
        ("e3", ["e4"]),
        ("e4", []),
    ]:
        uid, n = _node(name, refs)
        nodes[uid] = n
    return {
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


@pytest.fixture
def manifest():
    d = _manifest_dict()
    mt = _load_manifest_types()
    if mt is not None:
        return mt.manifest_from_dict(d)
    ns = _to_namespace({k: v for k, v in d.items() if k != "nodes"})
    ns.nodes = {uid: _to_namespace(n) for uid, n in d["nodes"].items()}
    return ns


E0 = "entity.s.e0"
E1 = "entity.s.e1"
E2 = "entity.s.e2"
E3 = "entity.s.e3"
E4 = "entity.s.e4"


def test_up_one(manifest):
    assert list(dependency_graph.neighborhood(manifest, [E2], up=1, down=0)) == [E2, E3]


def test_up_unlimited(manifest):
    assert list(dependency_graph.neighborhood(manifest, [E2], up=None, down=0)) == [E2, E3, E4]


def test_down_unlimited(manifest):
    assert list(dependency_graph.neighborhood(manifest, [E2], up=0, down=None)) == [E0, E1, E2]


def test_zero_zero(manifest):
    assert list(dependency_graph.neighborhood(manifest, [E2], up=0, down=0)) == [E2]


def test_unknown_id_raises(manifest):
    with pytest.raises(dependency_graph.GraphError):
        dependency_graph.neighborhood(manifest, ["entity.s.zz"])


def test_graph_error_is_value_error():
    assert issubclass(dependency_graph.GraphError, ValueError)