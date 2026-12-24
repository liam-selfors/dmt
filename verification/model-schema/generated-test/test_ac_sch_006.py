# hotdocs-criterion: sha256:10cfe10f4608f1f18f9fe6693ee501a7fca4c6238d12602768714e45f5aeac75
import copy

import pytest

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


BASE = {
    "version": 1,
    "api": {
        "title": "Shop",
        "current_user": {"entity": "ref('app_user')"},
        "not_found": {"app_user": "unknown_user"},
        "max_body_bytes": 65536,
        "resources": [
            {
                "entity": "ref('product')",
                "path": "/products",
                "key": "slug",
                "columns": ["slug", "name"],
                "access": "public",
                "operations": {
                    "list": {
                        "filters": ["kind"],
                        "sort": ["-name", "slug"],
                        "page_size": 20,
                    },
                    "get": {},
                    "create": {
                        "columns": ["slug"],
                        "access": "signed_in",
                        "guard": "a.b:c",
                        "conflict": "taken",
                    },
                },
            }
        ],
        "routes": [
            {
                "name": "order_product",
                "method": "post",
                "path": "/products/{product.slug}/orders",
                "handler": "shop.rules:order",
                "lock": "ref('orders')",
                "body": "NewOrder",
                "query": {"dry": {"type": "boolean", "required": False}},
                "response": ["Order"],
                "status": 201,
                "refusals": {"sold_out": 409},
            }
        ],
        "shapes": {
            "NewOrder": {"n": {"type": "integer", "min": 1, "max": 9}},
            "Order": {
                "p": {"column": "product.slug"},
                "lines": ["NewOrder"],
                "on": "date",
            },
        },
    },
}


def _set_colour(d):
    d["api"]["colour"] = 1


def _resource_path(d):
    d["api"]["resources"][0]["path"] = "products"


def _route_path(d):
    d["api"]["routes"][0]["path"] = "/a/{product}"


def _handler(d):
    d["api"]["routes"][0]["handler"] = "shop.rules"


def _refusal_code(d):
    d["api"]["routes"][0]["refusals"] = {"Sold Out": 409}


def _refusal_status(d):
    d["api"]["routes"][0]["refusals"] = {"sold_out": 500}


def _page_size(d):
    d["api"]["resources"][0]["operations"]["list"]["page_size"] = 0


def _max_body(d):
    d["api"]["max_body_bytes"] = 0


def _method(d):
    d["api"]["routes"][0]["method"] = "GET"


def _operations(d):
    d["api"]["resources"][0]["operations"] = {}


def _response(d):
    d["api"]["routes"][0]["response"] = ["Order", "Order"]


def _extra_shape(d):
    d["api"]["shapes"]["order"] = {"n": {"type": "integer", "min": 1, "max": 9}}


def _no_entity(d):
    del d["api"]["resources"][0]["entity"]


def _column_ref(d):
    d["api"]["shapes"]["Order"]["p"] = {"column": "slug"}


CASES = [
    (_set_colour, "unknown key colour"),
    (_resource_path, "invalid path products"),
    (_route_path, "invalid path /a/{product}"),
    (_handler, "invalid import path shop.rules"),
    (_refusal_code, "invalid code Sold Out"),
    (_refusal_status, "must be between 400 and 499"),
    (_page_size, "must be between 1 and 200"),
    (_max_body, "must be at least 1"),
    (_method, "must be one of get, post, put, patch, delete"),
    (_operations, "must not be empty"),
    (_response, "must have exactly one item"),
    (_extra_shape, "invalid name order"),
    (_no_entity, "missing required key entity"),
    (_column_ref, "invalid column reference slug"),
]


def test_base_document_is_valid():
    issues = model_schema.validate(copy.deepcopy(BASE))
    assert list(issues) == []


@pytest.mark.parametrize(
    "mutate, message", CASES, ids=[c[1] for c in CASES]
)
def test_single_violation_gives_one_issue(mutate, message):
    doc = copy.deepcopy(BASE)
    mutate(doc)
    issues = list(model_schema.validate(doc))
    messages = [field(i, "message") for i in issues]
    assert len(issues) == 1, messages
    assert messages[0] == message