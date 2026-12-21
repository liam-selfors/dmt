# hotdocs-criterion: sha256:b7284ff840bb5166d7fdf69783836e4366ace9e3f840058e5c7965ddc409801a
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import selector_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(selector_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(os.getcwd()).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir():
                if p not in seen:
                    seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "manifest_from_dict"):
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            try:
                return load_module(str(path), "manifest_types")
            except Exception:
                continue
    return None


def _node(name):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": ["x"],
        "owner": None,
        "meta": {},
        "columns": [],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict():
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.a": _node("a"),
            "entity.shop.b": _node("b"),
        },
    }


@pytest.fixture
def manifest():
    d = _manifest_dict()
    mt = _manifest_types()
    if mt is not None:
        try:
            return mt.manifest_from_dict(d)
        except Exception:
            pass
    nodes = {uid: SimpleNamespace(**n) for uid, n in d["nodes"].items()}
    return SimpleNamespace(
        metadata=d["metadata"],
        project_name=d["project_name"],
        target_name=d["target_name"],
        adapter_type=d["adapter_type"],
        defaults=d["defaults"],
        nodes=nodes,
    )


MALFORMED = [
    (["colour:red"], "colour:red"),
    (["tag:"], "tag:"),
    (["state:changed"], "state:changed"),
    (["resource_type:view"], "resource_type:view"),
    (["++a"], "++a"),
    (["a++"], "a++"),
    (["@+a"], "@+a"),
    (["tag:x", "state:changed"], "state:changed"),
]


@pytest.mark.parametrize("selection,atom", MALFORMED)
def test_malformed_atom_raises_naming_atom(manifest, selection, atom):
    with pytest.raises(selector_engine.SelectorError) as excinfo:
        selector_engine.select(manifest, selection, previous=None)
    message = str(excinfo.value)
    assert atom in message
    assert "requires --state" not in message


def test_state_modified_without_previous_requires_state(manifest):
    with pytest.raises(selector_engine.SelectorError) as excinfo:
        selector_engine.select(manifest, ["state:modified"], previous=None)
    assert "state selection requires --state" in str(excinfo.value)


def test_selector_error_is_value_error():
    assert issubclass(selector_engine.SelectorError, ValueError)