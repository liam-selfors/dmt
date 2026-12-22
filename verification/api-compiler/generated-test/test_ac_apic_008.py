# hotdocs-criterion: sha256:ae0a3f062c1428078e84debcc93a3480f034a4746b60a1903ac9dc2ffa03b70a
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import api_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dependency_path(slug):
    gen = next(p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen")
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _manifest_types():
    path, module_name = _dependency_path("manifest-types")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _shop_manifest():
    mt = _manifest_types()
    Column = mt.Column
    KeyConstraint = mt.KeyConstraint
    ForeignKey = mt.ForeignKey
    Node = mt.Node

    app_user = Node(
        unique_id="entity.shop.app_user",
        resource_type="entity",
        package="shop",
        name="app_user",
        columns=[
            Column(name="user_id", type="bigint"),
            Column(name="handle", type="string(40)"),
            Column(name="email", type="string(320)", classification="pii"),
            Column(name="is_admin", type="boolean"),
        ],
        primary_key=KeyConstraint(name="pk_app_user", columns=["user_id"]),
        unique_keys=[
            KeyConstraint(name="uq_app_user_handle", columns=["handle"]),
            KeyConstraint(name="uq_app_user_email", columns=["email"]),
        ],
    )
    price = Node(
        unique_id="entity.shop.price",
        resource_type="entity",
        package="shop",
        name="price",
        columns=[
            Column(name="product_id", type="bigint"),
            Column(name="day", type="date"),
            Column(name="amount", type="decimal(10,0)"),
        ],
        primary_key=KeyConstraint(name="pk_price", columns=["product_id", "day"]),
        foreign_keys=[
            ForeignKey(
                name="fk_price_product",
                columns=["product_id"],
                ref_unique_id="entity.shop.product",
                referenced_columns=["product_id"],
            )
        ],
    )
    product = Node(
        unique_id="entity.shop.product",
        resource_type="entity",
        package="shop",
        name="product",
        columns=[
            Column(name="product_id", type="bigint"),
            Column(name="slug", type="string(80)"),
            Column(name="name", type="string(200)"),
            Column(name="kind", type="string(20)", accepted_values=["book", "record"]),
        ],
        primary_key=KeyConstraint(name="pk_product", columns=["product_id"]),
        unique_keys=[KeyConstraint(name="uq_product_slug", columns=["slug"])],
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.app_user": app_user,
            "entity.shop.price": price,
            "entity.shop.product": product,
        },
    )


def _shape(api, name):
    for s in field(api, "shapes"):
        if field(s, "name") == name:
            return s
    raise AssertionError("no shape " + repr(name))


def _field_of(shape, name):
    for f in field(shape, "fields"):
        if field(f, "name") == name:
            return f
    raise AssertionError("no field " + repr(name))


def test_fields_compile_from_their_three_forms():
    section = {
        "shapes": {
            "Line": {"n": {"type": "int", "min": 1, "max": 9}},
            "Out": {
                "a": "varchar(5)",
                "b": ["Line"],
                "c": {"column": "product.kind"},
                "d": {"column": "product.kind", "nullable": True, "accepted_values": ["book"]},
                "e": "Line",
            },
        }
    }
    result = api_compiler.compile_api(section, _shop_manifest(), "shop")
    issues = list(field(result, "issues"))
    assert issues == []
    api = field(result, "api")
    assert api is not None

    line = _shape(api, "Line")
    out = _shape(api, "Out")

    n = _field_of(line, "n")
    assert field(n, "type") == "integer"
    assert field(n, "min") == 1
    assert field(n, "max") == 9

    a = _field_of(out, "a")
    assert field(a, "type") == "string(5)"

    b = _field_of(out, "b")
    assert field(b, "shape") == "Line"
    assert field(b, "list") is True
    assert field(b, "type") is None

    c = _field_of(out, "c")
    assert field(c, "type") == "string(20)"
    assert list(field(c, "accepted_values")) == ["book", "record"]

    d = _field_of(out, "d")
    assert field(d, "nullable") is True
    assert list(field(d, "accepted_values")) == ["book"]

    e = _field_of(out, "e")
    assert field(e, "shape") == "Line"
    assert field(e, "list") is False


@pytest.mark.parametrize(
    "spec, code",
    [
        ("Missing", "E403"),
        ("integr", "E404"),
        ({"column": "product.colour"}, "E402"),
        ({"column": "ghost.id"}, "E401"),
        ({"type": "string", "min": 1}, "E404"),
    ],
)
def test_bad_field_is_reported(spec, code):
    section = {"shapes": {"S": {"f": spec}}}
    result = api_compiler.compile_api(section, _shop_manifest(), "shop")
    issues = list(field(result, "issues"))
    assert field(result, "api") is None
    assert issues, "expected an issue"
    codes = {field(i, "code") for i in issues}
    assert codes == {code}
    for i in issues:
        assert field(i, "pointer").startswith("/api/shapes/S")


def test_shape_cycle_is_e403_once_per_shape_in_cycle():
    section = {
        "shapes": {
            "A": {"b": "B"},
            "B": {"a": ["A"]},
            "C": {"a": "A"},
        }
    }
    result = api_compiler.compile_api(section, _shop_manifest(), "shop")
    issues = list(field(result, "issues"))
    assert field(result, "api") is None
    found = sorted((field(i, "code"), field(i, "pointer")) for i in issues)
    assert found == [("E403", "/api/shapes/A"), ("E403", "/api/shapes/B")]