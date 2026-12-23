# hotdocs-criterion: sha256:6853fe4b31f82be17b65785489789ea9798524244fe073008b0b62edfa2afe70
import copy
import importlib.util
import os
import sys
from pathlib import Path

import api_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable=True, classification=None, accepted_values=None):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": classification,
        "tags": [],
        "accepted_values": accepted_values,
        "meta": {},
        "renamed_from": None,
    }


def _key(name, columns):
    return {"name": name, "columns": columns, "enforcement": "auto"}


def _node(name, columns, primary_key, unique_keys=None, foreign_keys=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": None,
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }


def _shop_manifest():
    mt = _manifest_types()
    app_user = _node(
        "app_user",
        [
            _column("user_id", "bigint", nullable=False),
            _column("handle", "string(40)"),
            _column("email", "string(320)", classification="pii"),
            _column("is_admin", "boolean"),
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
            _column("product_id", "bigint", nullable=False),
            _column("day", "date", nullable=False),
            _column("amount", "decimal(10,0)"),
        ],
        _key("pk_price", ["product_id", "day"]),
        foreign_keys=[
            {
                "name": "fk_price_product",
                "columns": ["product_id"],
                "ref_unique_id": "entity.shop.product",
                "referenced_columns": ["product_id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
    )
    product = _node(
        "product",
        [
            _column("product_id", "bigint", nullable=False),
            _column("slug", "string(80)"),
            _column("name", "string(200)"),
            _column("kind", "string(20)", accepted_values=["book", "record"]),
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


def _section():
    first = {
        "entity": "ref('app_user')",
        "path": "/users",
        "access": "public",
        "operations": {"list": {}},
    }
    second = {
        "entity": "ref('product')",
        "path": "/products",
        "key": "slug",
        "columns": ["SLUG", "name", "kind"],
        "access": "public",
        "operations": {
            "list": {
                "filters": ["kind"],
                "sort": ["-name"],
                "page_size": 20,
                "access": "public",
            }
        },
    }
    third = copy.deepcopy(second)
    third["path"] = "/goods"
    return {"resources": [first, second, third]}


def _sort(endpoint):
    return [(field(s, "column"), bool(field(s, "descending"))) for s in field(endpoint, "sort")]


def test_ac_apic_002_list_endpoints():
    manifest = _shop_manifest()
    result = api_compiler.compile_api(_section(), manifest, "shop")
    assert list(field(result, "issues")) == []
    api = field(result, "api")
    assert api is not None
    endpoints = list(field(api, "endpoints"))

    names = [field(e, "name") for e in endpoints]
    assert names == ["list_product_2", "list_product", "list_app_user"]

    goods, product, user = endpoints
    assert field(goods, "path") == "/goods"
    assert field(product, "path") == "/products"
    assert field(user, "path") == "/users"

    for e in endpoints:
        assert field(e, "kind") == "list"
        assert field(e, "method") == "get"

    assert list(field(user, "columns")) == ["user_id", "handle", "is_admin"]
    assert _sort(user) == [("user_id", False)]
    assert field(user, "page_size") == 50

    assert list(field(product, "columns")) == ["slug", "name", "kind"]
    assert list(field(product, "filters")) == ["kind"]
    assert field(product, "page_size") == 20
    assert _sort(product) == [("name", True), ("product_id", False)]

    assert list(field(goods, "columns")) == ["slug", "name", "kind"]
    assert list(field(goods, "filters")) == ["kind"]
    assert field(goods, "page_size") == 20
    assert _sort(goods) == [("name", True), ("product_id", False)]


def test_ac_apic_002_unknown_and_repeated_columns():
    manifest = _shop_manifest()
    section = _section()
    section["resources"][1]["columns"].append("colour")
    section["resources"][1]["operations"]["list"]["sort"] = ["-name", "name"]

    result = api_compiler.compile_api(section, manifest, "shop")
    assert field(result, "api") is None
    issues = list(field(result, "issues"))

    found = sorted((field(i, "code"), field(i, "pointer")) for i in issues)
    assert found == sorted([
        ("E402", "/api/resources/1/columns/3"),
        ("E405", "/api/resources/1/operations/list/sort/1"),
    ])

    e402 = [i for i in issues if field(i, "code") == "E402"][0]
    message = field(e402, "message")
    assert "product" in message
    assert "colour" in message