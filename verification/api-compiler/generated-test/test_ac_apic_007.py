# hotdocs-criterion: sha256:9d87594ce6eee1944167ca51de3a6b7dc8299a8e96e87594b9e3b05fb1bde72c
"""AC-APIC-007: each route becomes a bound Endpoint; get/body/lock, shape and query checks."""
import copy
import importlib.util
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
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _column(name, type_, nullable=True, classification=None, accepted_values=None):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": classification,
        "tags": [], "accepted_values": accepted_values, "meta": {}, "renamed_from": None,
    }


def _key(name, columns):
    return {"name": name, "columns": columns, "enforcement": "auto"}


def _node(name, columns, primary_key, unique_keys=None, foreign_keys=None):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": None, "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key,
        "unique_keys": unique_keys or [], "foreign_keys": foreign_keys or [],
        "checks": [], "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": None,
    }


def shop_manifest():
    mt = _dependency("manifest-types")
    nodes = {
        "entity.shop.app_user": _node(
            "app_user",
            [
                _column("user_id", "bigint", nullable=False),
                _column("handle", "string(40)"),
                _column("email", "string(320)", classification="pii"),
                _column("is_admin", "boolean"),
            ],
            _key("pk_app_user", ["user_id"]),
            unique_keys=[_key("uq_app_user_handle", ["handle"]),
                         _key("uq_app_user_email", ["email"])],
        ),
        "entity.shop.price": _node(
            "price",
            [
                _column("product_id", "bigint", nullable=False),
                _column("day", "date", nullable=False),
                _column("amount", "decimal(10,0)"),
            ],
            _key("pk_price", ["product_id", "day"]),
            foreign_keys=[{
                "name": "fk_price_product", "columns": ["product_id"],
                "ref_unique_id": "entity.shop.product", "referenced_columns": ["product_id"],
                "on_delete": "no_action", "on_update": "no_action",
                "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
            }],
        ),
        "entity.shop.product": _node(
            "product",
            [
                _column("product_id", "bigint", nullable=False),
                _column("slug", "string(80)"),
                _column("name", "string(200)"),
                _column("kind", "string(20)", accepted_values=["book", "record"]),
            ],
            _key("pk_product", ["product_id"]),
            unique_keys=[_key("uq_product_slug", ["slug"])],
        ),
    }
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    })


BASE_ROUTE = {
    "name": "order",
    "method": "post",
    "path": "/products/{product.slug}/orders",
    "handler": "m.n:f",
    "access": "public",
    "lock": "ref('price')",
    "body": "New",
    "query": {"dry": {"type": "boolean", "required": False}},
    "response": ["Out"],
    "status": 201,
    "refusals": {"sold_out": 409},
}

SHAPES = {"New": {"n": "integer"}, "Out": {"s": "string"}}


def compile_route(route):
    section = {"routes": [route], "shapes": copy.deepcopy(SHAPES)}
    return api_compiler.compile_api(section, shop_manifest(), "shop")


def only_endpoint(result):
    issues = list(field(result, "issues"))
    assert issues == [], [(field(i, "code"), field(i, "pointer")) for i in issues]
    api = field(result, "api")
    assert api is not None
    endpoints = list(field(api, "endpoints"))
    assert len(endpoints) == 1
    return endpoints[0]


def issue_pairs(result):
    issues = list(field(result, "issues"))
    assert issues, "expected issues"
    assert field(result, "api") is None
    return [(field(i, "code"), field(i, "pointer")) for i in issues]


def test_bound_endpoint_fields():
    ep = only_endpoint(compile_route(copy.deepcopy(BASE_ROUTE)))
    assert field(ep, "kind") == "bound"
    assert field(ep, "name") == "order"
    assert field(ep, "method") == "post"
    assert field(ep, "access") == "public"
    assert field(ep, "handler") == "m.n:f"
    assert field(ep, "lock") == "entity.shop.price"
    assert field(ep, "body") == "New"
    query = list(field(ep, "query"))
    assert len(query) == 1
    q = query[0]
    assert field(q, "name") == "dry"
    assert field(q, "type") == "boolean"
    assert field(q, "required") is False
    response = field(ep, "response")
    assert field(response, "shape") == "Out"
    assert field(response, "list") is True
    assert field(ep, "status") == 201
    assert dict(field(ep, "refusals")) == {"sold_out": 409}
    assert len(list(field(ep, "lookups"))) == 1


def test_response_not_a_list():
    route = copy.deepcopy(BASE_ROUTE)
    route["response"] = "Out"
    ep = only_endpoint(compile_route(route))
    response = field(ep, "response")
    assert field(response, "shape") == "Out"
    assert field(response, "list") is False


def test_no_response_is_none():
    route = copy.deepcopy(BASE_ROUTE)
    del route["response"]
    ep = only_endpoint(compile_route(route))
    assert field(ep, "response") is None


def test_get_with_lock_and_body_is_e405_at_each():
    route = copy.deepcopy(BASE_ROUTE)
    route["method"] = "get"
    pairs = issue_pairs(compile_route(route))
    assert ("E405", "/api/routes/0/lock") in pairs, pairs
    assert ("E405", "/api/routes/0/body") in pairs, pairs


def test_body_naming_no_shape_is_e403():
    route = copy.deepcopy(BASE_ROUTE)
    route["body"] = "Nope"
    pairs = issue_pairs(compile_route(route))
    assert ("E403", "/api/routes/0/body") in pairs, pairs


@pytest.mark.parametrize("name, spec", [
    ("shaped", "New"),
    ("listed", ["integer"]),
    ("maybe", {"type": "integer", "nullable": True}),
])
def test_bad_query_field_is_e404(name, spec):
    route = copy.deepcopy(BASE_ROUTE)
    route["query"] = {name: spec}
    pairs = issue_pairs(compile_route(route))
    prefix = "/api/routes/0/query/" + name
    assert any(code == "E404" and (pointer == prefix or pointer.startswith(prefix + "/"))
               for code, pointer in pairs), pairs


def test_query_field_named_like_path_param_is_e405():
    route = copy.deepcopy(BASE_ROUTE)
    route["query"] = {"product_slug": "integer"}
    pairs = issue_pairs(compile_route(route))
    prefix = "/api/routes/0/query/product_slug"
    assert any(code == "E405" and (pointer == prefix or pointer.startswith(prefix + "/"))
               for code, pointer in pairs), pairs