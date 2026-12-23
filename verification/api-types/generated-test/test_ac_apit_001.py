# hotdocs-criterion: sha256:0211008b85d1419fb1d859ababb8c9c84fc35b7691da18045bb5e72450d506bb
import copy
import json

import api_types
from api_types import Api, Endpoint, Field, Lookup, Shape, api_from_dict, api_to_dict


ENDPOINT_KEYS = [
    "name", "kind", "method", "path", "lookups", "access", "guard",
    "entity", "columns", "filters", "sort", "page_size", "parent",
    "handler", "lock", "body", "query", "response", "status", "refusals",
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_api():
    line = Shape(
        name="OrderLine",
        fields=[
            Field(name="sku", type="string(10)"),
            Field(name="qty", type="integer", min=1, max=99),
        ],
    )
    order = Shape(
        name="Order",
        fields=[
            Field(name="side", type="string(4)", accepted_values=["fan", "soup"]),
            Field(name="lines", shape="OrderLine", list=True),
        ],
    )

    product_lookup = Lookup(
        entity="entity.shop.product",
        missing="unknown_product",
        columns=[{"column": "slug", "param": "product_slug"}],
    )
    list_ep = Endpoint(
        name="list_price_reading",
        kind="list",
        method="get",
        path="/products/{product_slug}/prices",
        lookups=[product_lookup],
        access="public",
        guard=None,
        entity="entity.shop.price_reading",
        columns=["price", "reading_date"],
        filters=["price", "reading_date"],
        sort=[{"column": "reading_date", "descending": True}],
        page_size=50,
        parent=[["product_id", "product_id"]],
    )

    get_lookup = Lookup(
        entity="entity.shop.price_reading",
        missing="unknown_price_reading",
        columns=[
            {"column": "product_id", "param": "product_id"},
            {"column": "reading_date", "param": "reading_date"},
        ],
    )
    get_ep = Endpoint(
        name="get_price_reading",
        kind="get",
        method="get",
        path="/readings/{product_id}/{reading_date}",
        lookups=[get_lookup],
        access="signed_in",
        entity="entity.shop.price_reading",
        columns=["price", "reading_date"],
    )

    bound_lookup = Lookup(
        entity="entity.shop.product",
        missing="unknown_product",
        columns=[{"column": "slug", "param": "product_slug"}],
    )
    bound_ep = Endpoint(
        name="place_order",
        kind="bound",
        method="post",
        path="/products/{product_slug}/orders",
        lookups=[bound_lookup],
        access="signed_in",
        guard="shop.guards.can_order",
        handler="shop.handlers.place_order",
        lock="entity.shop.product",
        body="Order",
        query=[Field(name="dry_run", type="boolean", required=False)],
        response={"shape": "Order", "list": False},
        status=201,
        refusals={"sold_out": 409, "unknown_product": 404},
    )

    return Api(
        title="shop",
        user={"entity": "entity.shop.app_user", "key": "user_id"},
        max_body_bytes=1048576,
        missing={
            "entity.shop.app_user": "unknown_user",
            "entity.shop.product": "unknown_product",
        },
        shapes=[line, order],
        endpoints=[list_ep, get_ep, bound_ep],
    )


def test_ac_apit_001_round_trip_and_key_order():
    a = build_api()
    snapshot = copy.deepcopy(a)

    d = api_to_dict(a)
    result = api_from_dict(json.loads(json.dumps(d)))

    assert result == a
    assert isinstance(result, Api)
    assert len(field(result, "endpoints")) == 3
    for ep in field(result, "endpoints"):
        assert isinstance(ep, Endpoint)
        for lk in field(ep, "lookups"):
            assert isinstance(lk, Lookup)
        for q in field(ep, "query"):
            assert isinstance(q, Field)
    bound = field(result, "endpoints")[2]
    assert len(field(bound, "query")) == 1
    assert len(field(result, "shapes")) == 2
    for sh in field(result, "shapes"):
        assert isinstance(sh, Shape)
        assert len(field(sh, "fields")) == 2
        for f in field(sh, "fields"):
            assert isinstance(f, Field)

    assert list(d) == ["title", "user", "max_body_bytes", "missing", "shapes", "endpoints"]
    assert len(d["endpoints"]) == 3
    for ep_dict in d["endpoints"]:
        assert list(ep_dict) == ENDPOINT_KEYS

    for ep_dict in d["endpoints"]:
        for key in ENDPOINT_KEYS:
            value = ep_dict[key]
            if isinstance(value, list):
                value.append("extra")
    assert a == snapshot
    assert api_to_dict(a) == api_to_dict(snapshot)