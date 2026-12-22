# hotdocs-criterion: sha256:1a5080fda715e38546ebf7222508859bc8795ecb7fa69abab99cb8996aa42116
"""AC-APIC-006: the signed-in user and the guards that need one.

Covers R-APIC-006.
"""

import copy
import importlib.util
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


def _gen_dir():
    return next(
        p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _shop_manifest():
    mt = _manifest_types()

    app_user = mt.Node(
        unique_id="entity.shop.app_user",
        resource_type="entity",
        package="shop",
        name="app_user",
        columns=[
            mt.Column(name="user_id", type="bigint"),
            mt.Column(name="handle", type="string(40)"),
            mt.Column(name="email", type="string(320)", classification="pii"),
            mt.Column(name="is_admin", type="boolean"),
        ],
        primary_key=mt.KeyConstraint(name="pk_app_user", columns=["user_id"]),
        unique_keys=[
            mt.KeyConstraint(name="uq_app_user_handle", columns=["handle"]),
            mt.KeyConstraint(name="uq_app_user_email", columns=["email"]),
        ],
    )
    price = mt.Node(
        unique_id="entity.shop.price",
        resource_type="entity",
        package="shop",
        name="price",
        columns=[
            mt.Column(name="product_id", type="bigint"),
            mt.Column(name="day", type="date"),
            mt.Column(name="amount", type="decimal(10,0)"),
        ],
        primary_key=mt.KeyConstraint(name="pk_price", columns=["product_id", "day"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_price_product",
                columns=["product_id"],
                ref_unique_id="entity.shop.product",
                referenced_columns=["product_id"],
            )
        ],
    )
    product = mt.Node(
        unique_id="entity.shop.product",
        resource_type="entity",
        package="shop",
        name="product",
        columns=[
            mt.Column(name="product_id", type="bigint"),
            mt.Column(name="slug", type="string(80)"),
            mt.Column(name="name", type="string(200)"),
            mt.Column(name="kind", type="string(20)", accepted_values=["book", "record"]),
        ],
        primary_key=mt.KeyConstraint(name="pk_product", columns=["product_id"]),
        unique_keys=[mt.KeyConstraint(name="uq_product_slug", columns=["slug"])],
    )
    nodes = {}
    for node in (app_user, price, product):
        nodes[node.unique_id] = node
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


BASE_SECTION = {
    "current_user": {"entity": "ref('app_user')"},
    "routes": [
        {
            "name": "buy",
            "method": "post",
            "path": "/buy",
            "handler": "m:f",
            "guard": "m:g",
        }
    ],
}


def _section():
    return copy.deepcopy(BASE_SECTION)


def _issues(result):
    return list(field(result, "issues"))


def _find(result, code, pointer):
    return [
        i
        for i in _issues(result)
        if field(i, "code") == code and field(i, "pointer") == pointer
    ]


def _describe(result):
    return [
        (field(i, "code"), field(i, "pointer"), field(i, "message"))
        for i in _issues(result)
    ]


def test_current_user_gives_user_and_signed_in_guarded_endpoint():
    result = api_compiler.compile_api(_section(), _shop_manifest(), "shop")
    assert _issues(result) == [], _describe(result)
    api = field(result, "api")
    assert api is not None

    user = field(api, "user")
    assert user is not None
    assert dict(user) == {"entity": "entity.shop.app_user", "key": "user_id"}

    endpoints = [e for e in field(api, "endpoints") if field(e, "name") == "buy"]
    assert len(endpoints) == 1
    endpoint = endpoints[0]
    assert field(endpoint, "access") == "signed_in"
    assert field(endpoint, "guard") == "m:g"


def test_signed_in_route_without_current_user_is_e406():
    section = _section()
    del section["current_user"]
    result = api_compiler.compile_api(section, _shop_manifest(), "shop")
    assert field(result, "api") is None
    matches = _find(result, "E406", "/api/routes/0")
    assert matches, _describe(result)
    assert any("buy" in field(i, "message") for i in matches), _describe(result)


def test_guard_on_public_route_is_e406_at_guard():
    section = _section()
    section["routes"][0]["access"] = "public"
    result = api_compiler.compile_api(section, _shop_manifest(), "shop")
    assert field(result, "api") is None
    matches = _find(result, "E406", "/api/routes/0/guard")
    assert matches, _describe(result)


def test_current_user_with_composite_primary_key_is_e406():
    section = _section()
    section["current_user"] = {"entity": "ref('price')"}
    result = api_compiler.compile_api(section, _shop_manifest(), "shop")
    assert field(result, "api") is None
    matches = _find(result, "E406", "/api/current_user/entity")
    assert matches, _describe(result)


def test_signed_in_resource_list_without_current_user_is_e406():
    section = {
        "resources": [
            {
                "entity": "ref('product')",
                "path": "/products",
                "operations": {"list": {}},
            }
        ]
    }
    result = api_compiler.compile_api(section, _shop_manifest(), "shop")
    assert field(result, "api") is None
    matches = _find(result, "E406", "/api/resources/0/operations/list")
    assert matches, _describe(result)
    assert any("list_product" in field(i, "message") for i in matches), _describe(
        result
    )