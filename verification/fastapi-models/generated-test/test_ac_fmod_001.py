# hotdocs-criterion: sha256:fc9784d669397fcb5f3c90105a84059dbd7527a75758ad9e20e51db7ca5c3bee
import importlib.util
import sys
import uuid
from pathlib import Path

import pytest
import pydantic

import fastapi_models


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(fastapi_models.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _api_types():
    return _load_dependency("api-types")


def _manifest_types():
    return _load_dependency("manifest-types")


def _empty_manifest():
    mt = _manifest_types()
    return mt.manifest_from_dict(
        {
            "metadata": mt.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )


def _import_text(text, tmp_path):
    name = "fmod_gen_" + uuid.uuid4().hex
    path = tmp_path / (name + ".py")
    path.write_text(text, encoding="utf-8")
    return load_module(str(path), name)


def _order_api():
    at = _api_types()
    Shape = at.Shape
    Field = at.Field
    order = Shape(
        name="Order",
        fields=[
            Field(name="lines", shape="Line", list=True),
            Field(name="note", type="string", nullable=True, required=False),
            Field(name="class", type="integer", required=False),
            Field(name="json", type="string"),
            Field(name="first", shape="Line"),
        ],
    )
    line = Shape(name="Line", fields=[Field(name="n", type="integer")])
    return at.Api(title="shop", shapes=[order, line])


def _base_dict():
    return {"lines": [{"n": 1}], "json": "x", "first": {"n": 2}}


def test_ac_fmod_001_models_roundtrip_and_names(tmp_path):
    manifest = _empty_manifest()
    api = _order_api()
    text = fastapi_models.models_source(api, manifest)
    assert isinstance(text, str)
    module = _import_text(text, tmp_path)
    Order = getattr(module, "Order")

    d = _base_dict()
    obj = Order.model_validate(d)
    assert obj.model_dump(by_alias=True, exclude_unset=True) == d

    pn = fastapi_models.python_name
    assert pn("class") == "class_"
    assert pn("json") == "json_"
    assert pn("json_") == "json__"
    assert pn("list") == "list_"
    assert pn("model_id") == "model_id_"
    assert pn("Order") == "Order_"
    assert pn("note") == "note"


def test_ac_fmod_001_validation_refusals_and_acceptance(tmp_path):
    manifest = _empty_manifest()
    text = fastapi_models.models_source(_order_api(), manifest)
    module = _import_text(text, tmp_path)
    Order = getattr(module, "Order")

    extra = _base_dict()
    extra["unexpected"] = 1
    with pytest.raises(pydantic.ValidationError):
        Order.model_validate(extra)

    no_json = _base_dict()
    del no_json["json"]
    with pytest.raises(pydantic.ValidationError):
        Order.model_validate(no_json)

    class_null = _base_dict()
    class_null["class"] = None
    with pytest.raises(pydantic.ValidationError):
        Order.model_validate(class_null)

    lines_null = _base_dict()
    lines_null["lines"] = None
    with pytest.raises(pydantic.ValidationError):
        Order.model_validate(lines_null)

    note_null = _base_dict()
    note_null["note"] = None
    obj = Order.model_validate(note_null)
    assert obj.model_dump(by_alias=True, exclude_unset=True) == note_null


def test_ac_fmod_001_empty_api_imports_and_deterministic(tmp_path):
    at = _api_types()
    manifest = _empty_manifest()
    api = at.Api(title="x")
    first = fastapi_models.models_source(api, manifest)
    second = fastapi_models.models_source(api, manifest)
    assert first == second
    _import_text(first, tmp_path)

    full_a = fastapi_models.models_source(_order_api(), manifest)
    full_b = fastapi_models.models_source(_order_api(), manifest)
    assert full_a == full_b