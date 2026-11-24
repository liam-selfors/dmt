# hotdocs-criterion: sha256:25e0a293e2f0b41ca741f9f84bc45a1886dfe77188a540789f02d7ffe7b795c2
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


def _manifest_types():
    gen = next(p for p in Path(selector_engine.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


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


def _manifest():
    mt = _manifest_types()
    d = {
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
            "entity.shop.a": _node("a"),
            "entity.shop.b": _node("b"),
        },
    }
    return mt.manifest_from_dict(d)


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
def test_malformed_atom_named_even_without_previous(selection, atom):
    manifest = _manifest()
    with pytest.raises(selector_engine.SelectorError) as exc:
        selector_engine.select(manifest, selection, previous=None)
    message = str(exc.value)
    assert atom in message
    assert "state selection requires --state" not in message


def test_well_formed_state_without_previous_requires_state():
    manifest = _manifest()
    with pytest.raises(selector_engine.SelectorError) as exc:
        selector_engine.select(manifest, ["state:modified"], previous=None)
    assert "state selection requires --state" in str(exc.value)


def test_selector_error_is_value_error():
    assert issubclass(selector_engine.SelectorError, ValueError)