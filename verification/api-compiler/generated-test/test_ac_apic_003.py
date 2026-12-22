# hotdocs-criterion: sha256:30c01154ac476ea45b15054bf9fd51edbab8891aa7940d30a47092fd04c17a86
import importlib.util
import sys
from pathlib import Path

import api_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _col(name, type_, classification=None, accepted_values=None, nullable=True):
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
    mt = _load_dependency("manifest-types")
    app_user = _node(
        "app_user",
        [
            _col("user_id", "bigint", nullable=False),
            _col("handle", "string(40)"),
            _col("email", "string(320)", classification="pii"),
            _col("is_admin", "boolean"),
        ],
        _key("pk_app_user", ["user_id"]),
        unique_keys=[_key("uq_app_user_handle", ["handle"]),
                     _key("uq_app_user_email", ["email"])],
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


def _issue_pairs(result):
    return [(field(i, "code"), field(i, "pointer")) for i in field(result, "issues")]


def _get_endpoint(api, entity):
    found = [e for e in field(api, "endpoints")
             if field(e, "kind") == "get" and field(e, "entity") == entity]
    assert len(found) == 1, found
    return found[0]


def test_get_paths_and_lookup():
    section = {
        "resources": [
            {"entity": "ref('product')", "path": "/products", "key": "slug",
             "access": "public", "operations": {"get": {}}},
            {"entity": "ref('price')", "path": "/prices",
             "access": "public", "operations": {"get": {}}},
            {"entity": "ref('app_user')", "path": "/users",
             "access": "public", "operations": {"get": {}}},
        ]
    }
    result = api_compiler.compile_api(section, shop_manifest(), "shop")
    assert list(field(result, "issues")) == []
    api = field(result, "api")
    assert api is not None

    product = _get_endpoint(api, "entity.shop.product")
    price = _get_endpoint(api, "entity.shop.price")
    user = _get_endpoint(api, "entity.shop.app_user")
    assert field(product, "path") == "/products/{product_slug}"
    assert field(price, "path") == "/prices/{price_product_id}/{price_day}"
    assert field(user, "path") == "/users/{app_user_user_id}"

    lookups = list(field(price, "lookups"))
    assert len(lookups) == 1
    lookup = lookups[0]
    assert field(lookup, "entity") == "entity.shop.price"
    assert field(lookup, "missing") == "unknown_price"
    cols = [(field(c, "column"), field(c, "param")) for c in field(lookup, "columns")]
    assert cols == [("product_id", "price_product_id"), ("day", "price_day")]


def test_key_not_unique_is_e407():
    section = {
        "resources": [
            {"entity": "ref('product')", "path": "/products", "key": "name",
             "access": "public", "operations": {"get": {}}},
            {"entity": "ref('price')", "path": "/prices",
             "access": "public", "operations": {"get": {}}},
            {"entity": "ref('app_user')", "path": "/users",
             "access": "public", "operations": {"get": {}}},
        ]
    }
    result = api_compiler.compile_api(section, shop_manifest(), "shop")
    assert field(result, "api") is None
    assert ("E407", "/api/resources/0/key") in _issue_pairs(result)


def test_get_on_row_path_is_e409():
    section = {
        "resources": [
            {"entity": "ref('product')", "path": "/products", "key": "slug",
             "access": "public", "operations": {"get": {}}},
            {"entity": "ref('price')", "path": "/products/{product.slug}/prices",
             "access": "public", "operations": {"get": {}}},
        ]
    }
    result = api_compiler.compile_api(section, shop_manifest(), "shop")
    assert field(result, "api") is None
    assert ("E409", "/api/resources/1/operations/get") in _issue_pairs(result)