# hotdocs-criterion: sha256:98cb081442ae580341a265a0320b68fa6948f8489cdf85b50cc3fbcdee0bbc71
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
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc


def _node_dict(name):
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
            "invocation_id": "inv-1",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.a": _node_dict("a"),
            "entity.shop.b": _node_dict("b"),
        },
    }


def _find_manifest_types():
    try:
        gen = next(
            p
            for p in Path(selector_engine.__file__).resolve().parents
            if p.name == "gen"
        )
    except StopIteration:
        return None
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return None
    try:
        return load_module(path, "manifest_types")
    except Exception:
        return None


@pytest.fixture(scope="module")
def manifest():
    d = _manifest_dict()
    mt = _find_manifest_types()
    if mt is not None and hasattr(mt, "manifest_from_dict"):
        try:
            return mt.manifest_from_dict(d)
        except Exception:
            pass
    nodes = AttrDict(
        {uid: AttrDict(n) for uid, n in d["nodes"].items()}
    )
    m = AttrDict(d)
    m["nodes"] = nodes
    return m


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


@pytest.mark.parametrize("selectors,atom", MALFORMED)
def test_malformed_atom_raises_naming_atom(manifest, selectors, atom):
    with pytest.raises(selector_engine.SelectorError) as excinfo:
        selector_engine.select(manifest, selectors, previous=None)
    message = str(excinfo.value)
    assert atom in message
    assert "state selection requires --state" not in message


def test_selector_error_is_value_error():
    assert issubclass(selector_engine.SelectorError, ValueError)


def test_well_formed_state_without_previous_requires_state(manifest):
    with pytest.raises(selector_engine.SelectorError) as excinfo:
        selector_engine.select(manifest, ["state:modified"], previous=None)
    assert "state selection requires --state" in str(excinfo.value)