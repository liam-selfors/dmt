# hotdocs-criterion: sha256:e82658418155d4c8f684232675096e21962f354cb6f02a630002a922dc1b40a5
"""AC-APIC-010: endpoint collisions are E405 and endpoints are sorted so a
literal path is never hidden behind a param."""

import copy
import importlib.util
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


def _gen_dir():
    return next(
        p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _type(text):
    ts = _dependency("type-system")
    return ts.format_type(ts.parse_type(text))


def _column(name, type_text, classification=None, accepted_values=None):
    return {
        "name": name,
        "type": _type(type_text),
        "nullable": True,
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
    return {"name": name, "columns": list(columns), "enforcement": "auto"}


def _node(name, columns, primary_key, unique_keys=(), foreign_keys=()):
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
        "unique_keys": list(unique_keys),
        "foreign_keys": list(foreign_keys),
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/shop.yml",
    }


def shop_manifest(extra_product_columns=()):
    mt = _dependency("manifest-types")
    app_user = _node(
        "app_user",
        [
            _column("user_id", "bigint"),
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
            _column("product_id", "bigint"),
            _column("day", "date"),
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
    product_columns = [
        _column("product_id", "bigint"),
        _column("slug", "string(80)"),
        _column("name", "string(200)"),
        _column("kind", "string(20)", accepted_values=["book", "record"]),
    ]
    for name, type_text in extra_product_columns:
        product_columns.append(_column(name, type_text))
    product = _node(
        "product",
        product_columns,
        _key("pk_product", ["product_id"]),
        unique_keys=[_key("uq_product_slug", ["slug"])],
    )
    data = {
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
    return mt.manifest_from_dict(data)


def base_section():
    return {
        "resources": [
            {
                "entity": "ref('product')",
                "path": "/products",
                "key": "slug",
                "access": "public",
                "operations": {"get": {}, "list": {}},
            }
        ],
        "routes": [
            {
                "name": "top",
                "method": "get",
                "path": "/products/top",
                "handler": "shop_api.routes:top",
                "access": "public",
            },
            {
                "name": "any",
                "method": "get",
                "path": "/{product.slug}",
                "handler": "shop_api.routes:any_page",
                "access": "public",
            },
            {
                "name": "about",
                "method": "get",
                "path": "/about",
                "handler": "shop_api.routes:about",
                "access": "public",
            },
        ],
    }


def _issues(result):
    return list(field(result, "issues"))


def _e405(result):
    return [i for i in _issues(result) if field(i, "code") == "E405"]


def _describe(result):
    return [
        (field(i, "code"), field(i, "pointer"), field(i, "message"))
        for i in _issues(result)
    ]


def test_endpoints_sorted_literal_before_param():
    result = api_compiler.compile_api(base_section(), shop_manifest(), "shop")
    assert _issues(result) == [], _describe(result)
    api = field(result, "api")
    assert api is not None
    names = [field(e, "name") for e in field(api, "endpoints")]
    assert names == ["about", "list_product", "top", "get_product", "any"]


def test_same_shape_route_collides_with_get_at_its_path():
    section = base_section()
    section["routes"][1]["path"] = "/products/{product.product_id}"
    result = api_compiler.compile_api(section, shop_manifest(), "shop")
    e405 = _e405(result)
    assert len(e405) == 1, _describe(result)
    issue = e405[0]
    assert field(issue, "pointer") == "/api/routes/1/path"
    message = field(issue, "message")
    assert "any" in message
    assert "get_product" in message
    assert field(result, "api") is None


def test_route_named_like_table_endpoint():
    section = base_section()
    section["routes"][0]["name"] = "list_product"
    result = api_compiler.compile_api(section, shop_manifest(), "shop")
    e405 = _e405(result)
    assert len(e405) == 1, _describe(result)
    assert field(e405[0], "pointer") == "/api/routes/0/name"
    assert field(result, "api") is None


def test_two_routes_with_one_name():
    section = base_section()
    section["routes"].append(
        {
            "name": "top",
            "method": "get",
            "path": "/products/best",
            "handler": "shop_api.routes:best",
            "access": "public",
        }
    )
    result = api_compiler.compile_api(section, shop_manifest(), "shop")
    e405 = _e405(result)
    assert len(e405) == 1, _describe(result)
    assert field(e405[0], "pointer") == "/api/routes/3/name"
    assert field(result, "api") is None


def test_post_beside_get_is_no_collision():
    section = base_section()
    section["routes"].append(
        {
            "name": "add_top",
            "method": "post",
            "path": "/products/top",
            "handler": "shop_api.routes:add_top",
            "access": "public",
        }
    )
    result = api_compiler.compile_api(section, shop_manifest(), "shop")
    assert _e405(result) == [], _describe(result)
    assert _issues(result) == [], _describe(result)
    assert field(result, "api") is not None


def test_filter_named_limit_collides():
    section = copy.deepcopy(base_section())
    section["resources"][0]["operations"]["list"] = {"filters": ["limit"]}
    manifest = shop_manifest(extra_product_columns=[("limit", "integer")])
    result = api_compiler.compile_api(section, manifest, "shop")
    e405 = _e405(result)
    assert len(e405) == 1, _describe(result)
    assert (
        field(e405[0], "pointer") == "/api/resources/0/operations/list/filters/0"
    )
    assert field(result, "api") is None