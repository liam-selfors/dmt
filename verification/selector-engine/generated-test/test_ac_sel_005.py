# hotdocs-criterion: sha256:b7499db75e2eef63f38309a711e21ea8fddf745607f2c560f789367366519f75
import importlib.util
import sys
from pathlib import Path

import pytest

import selector_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class AttrDict(dict):
    """A dict that also allows attribute access, as a manifest stand-in."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name)


def _find_manifest_types_path():
    candidates = []
    try:
        here = Path(selector_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p)
            candidates.append(p / "gen")
    except Exception:
        pass
    candidates.append(Path.cwd() / "gen")
    for gen in candidates:
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        if flat.is_file():
            return flat
        pkg = base / "manifest_types" / "__init__.py"
        if pkg.is_file():
            return pkg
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
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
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
    path = _find_manifest_types_path()
    if path is not None:
        try:
            mt = load_module(path, "manifest_types")
            return mt.manifest_from_dict(_manifest_dict())
        except Exception:
            pass
    d = _manifest_dict()
    nodes = AttrDict()
    for uid, n in d["nodes"].items():
        nodes[uid] = AttrDict(n)
    d["nodes"] = nodes
    d["metadata"] = AttrDict(d["metadata"])
    d["defaults"] = AttrDict(d["defaults"])
    return AttrDict(d)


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


@pytest.mark.parametrize("sel,atom", MALFORMED)
def test_malformed_atom_named(manifest, sel, atom):
    with pytest.raises(selector_engine.SelectorError) as exc_info:
        selector_engine.select(manifest, sel, previous=None)
    msg = str(exc_info.value)
    assert atom in msg
    assert "state selection requires --state" not in msg


def test_state_modified_without_previous(manifest):
    with pytest.raises(selector_engine.SelectorError) as exc_info:
        selector_engine.select(manifest, ["state:modified"], previous=None)
    assert "state selection requires --state" in str(exc_info.value)


def test_selector_error_is_value_error():
    assert issubclass(selector_engine.SelectorError, ValueError)