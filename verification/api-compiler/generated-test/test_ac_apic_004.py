# hotdocs-criterion: sha256:745894c7ae06852d025cf2a7f9772acf256b76926021874ff19bac2c8ec7709f
import copy
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import api_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _col(name, type_, nullable=True, classification=None, accepted_values=None):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": classification,
        "tags": [], "accepted_values": accepted_values, "meta": {},
        "renamed_from": None,
    }


def _key(name, columns):
    return {"name": name, "columns": list(columns), "enforcement": "auto"}


def _node(name, columns, primary_key, unique_keys=(), foreign_keys=()):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": None,
        "source_name": None, "description": "", "subject_area": None,
        "tags": [], "owner": None, "meta": {}, "columns": columns,
        "primary_key": primary_key, "unique_keys": list(unique_keys),
        "foreign_keys": list(foreign_keys), "checks": [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": None,
    }


def shop_manifest():
    mt = _dependency("manifest-types")
    app_user = _node(
        "app_user",
        [
            _col("user_id", "bigint", nullable=False),
            _col("handle", "string(40)"),
            _col("email", "string(320)", classification="pii"),
            _col("is_admin", "boolean"),
        ],
        _key("pk_app_user", ["user_id"]),
        unique_keys=[
            _key("uq_app_user_handle", ["handle"]),
            _key("uq_app_user_email", ["email"]),
        ],
    )
    price = _node(
        "price",
        [
            _col("product_id", "bigint", nullable=False),
            _col("day", "date", nullable=False),
            _col("amount", "decimal(10,0)"),
        ],
        _key("pk_price", ["product_id", "day"]),
        foreign_keys=[{
            "name": "fk_price_product", "columns": ["product_id"],
            "ref_unique_id": "entity.shop.product",
            "referenced_columns": ["product_id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False,
            "enforcement": "auto",
        }],
    )
    product = _node(
        "product",
        [
            _col("product_id", "bigint", nullable=False),
            _col("slug", "string(80)"),
            _col("name", "string(200)"),
            _col("kind", "string(20)", accepted_values=["book", "record"]),
        ],
        _key("pk_product", ["product_id"]),
        unique_keys=[_key("uq_product_slug", ["slug"])],
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.app_user": app_user,
            "entity.shop.price": price,
            "entity.shop.product": product,
        },
    }
    return mt.manifest_from_dict(d)


def section(path):
    return {
        "resources": [{
            "entity": "ref('price')",
            "path": path,
            "columns": ["amount", "day"],
            "access": "public",
            "operations": {"list": {}},
        }],
    }


def compile_path(path):
    return api_compiler.compile_api(copy.deepcopy(section(path)), shop_manifest(), "shop")


def test_path_lookup_and_parent():
    result = compile_path("/products/{Product.Slug}/prices")
    assert list(field(result, "issues")) == []
    api = field(result, "api")
    assert api is not None
    endpoints = list(field(api, "endpoints"))
    assert len(endpoints) == 1
    ep = endpoints[0]
    assert field(ep, "path") == "/products/{product_slug}/prices"
    parent = field(ep, "parent")
    assert parent is not None
    assert [list(p) for p in parent] == [["product_id", "product_id"]]
    lookups = list(field(ep, "lookups"))
    assert len(lookups) == 1
    lk = lookups[0]
    assert field(lk, "entity") == "entity.shop.product"
    assert field(lk, "missing") == "unknown_product"
    cols = [
        {"column": field(c, "column"), "param": field(c, "param")}
        for c in field(lk, "columns")
    ]
    assert cols == [{"column": "slug", "param": "product_slug"}]


@pytest.mark.parametrize(
    "path, code",
    [
        ("/a/{ghost.id}", "E401"),
        ("/a/{product.colour}", "E402"),
        ("/a/{product.name}", "E407"),
        ("/a/{product.slug}/{product.product_id}", "E405"),
        ("/a/{app_user.handle}", "E407"),
    ],
)
def test_path_errors(path, code):
    result = compile_path(path)
    issues = list(field(result, "issues"))
    assert field(result, "api") is None
    matching = [
        i for i in issues
        if field(i, "code") == code and field(i, "pointer") == "/api/resources/0/path"
    ]
    assert matching, [(field(i, "code"), field(i, "pointer"), field(i, "message")) for i in issues]
    if path == "/a/{app_user.handle}":
        assert any(
            "price" in field(i, "message") and "app_user" in field(i, "message")
            for i in matching
        )


def test_path_naming_more_than_one_row_is_e409():
    result = compile_path("/a/{product.slug}/{app_user.handle}")
    issues = list(field(result, "issues"))
    assert field(result, "api") is None
    assert any(field(i, "code") == "E409" for i in issues), [
        (field(i, "code"), field(i, "pointer"), field(i, "message")) for i in issues
    ]