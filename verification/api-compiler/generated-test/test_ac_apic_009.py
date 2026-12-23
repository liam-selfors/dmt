# hotdocs-criterion: sha256:94a2d086c74cdf4636196feadb86e360ea5ef45da1b22d92904af6b3a7b0a8aa
"""AC-APIC-009: unusable types and names in an API are E404."""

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
    gen = next(
        p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_, classification=None, accepted_values=None):
    return {
        "name": name,
        "type": type_,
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
    product = _node(
        "product",
        [
            _column("product_id", "bigint"),
            _column("slug", "string(80)"),
            _column("name", "string(200)"),
            _column("kind", "string(20)", accepted_values=["book", "record"]),
            _column("photo", "binary"),
            _column("meta_data", "json"),
            _column("seen_at", "timestamp_tz"),
            _column("_hidden", "string(5)"),
        ],
        _key("pk_product", ["product_id"]),
        unique_keys=[
            _key("uq_product_slug", ["slug"]),
            _key("uq_product_seen_at", ["seen_at"]),
        ],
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


def _list_section(columns, list_op=None, key=None, extra_ops=None):
    resource = {
        "entity": "ref('product')",
        "path": "/products",
        "access": "public",
        "columns": columns,
        "operations": {"list": list_op if list_op is not None else {}},
    }
    if key is not None:
        resource["key"] = key
    if extra_ops:
        resource["operations"].update(extra_ops)
    return {"resources": [resource]}


def _assert_e404_naming(result, name):
    issues = list(field(result, "issues"))
    assert issues, "expected an E404 naming " + repr(name)
    assert field(result, "api") is None
    codes = [field(i, "code") for i in issues]
    assert all(c == "E404" for c in codes), codes
    messages = [field(i, "message") for i in issues]
    assert any(name in m for m in messages), messages
    for i in issues:
        assert field(i, "pointer").startswith("/api")


CASES = [
    ("photo", _list_section(["slug", "photo"])),
    ("meta_data", _list_section(["slug", "meta_data"], {"filters": ["meta_data"]})),
    ("_hidden", _list_section(["slug", "_hidden"])),
    ("seen_at", _list_section(["slug", "seen_at"], key="seen_at", extra_ops={"get": {}})),
]


@pytest.mark.parametrize("name,section", CASES, ids=[c[0] for c in CASES])
def test_unusable_column_is_e404(name, section):
    result = api_compiler.compile_api(section, _shop_manifest(), "shop")
    _assert_e404_naming(result, name)


def test_shape_field_of_array_type_is_e404():
    section = _list_section(["slug"])
    section["shapes"] = {"Thing": {"tags": "array<integer>"}}
    result = api_compiler.compile_api(section, _shop_manifest(), "shop")
    _assert_e404_naming(result, "tags")


def test_json_column_returned_without_filter_is_fine():
    section = _list_section(["slug", "meta_data"])
    result = api_compiler.compile_api(section, _shop_manifest(), "shop")
    assert list(field(result, "issues")) == []
    assert field(result, "api") is not None