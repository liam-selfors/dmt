# hotdocs-criterion: sha256:87885ae539de6a6d65aceb38a5a5114025926d3aa7ebb2af911259bf6b6f4c69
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


def _dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, nullable=True, classification=None, accepted_values=None):
    return {
        "name": name,
        "type": type_text,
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
    mt = _dependency("manifest-types")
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


def test_ac_apic_001_title_body_missing_and_unknown_refs():
    manifest = _shop_manifest()

    # First: empty section
    first = api_compiler.compile_api({}, manifest, "shop")
    assert list(field(first, "issues")) == []
    api = field(first, "api")
    assert api is not None
    assert field(api, "title") == "shop"
    assert field(api, "max_body_bytes") == 1048576
    assert field(api, "user") is None
    assert list(field(api, "shapes")) == []
    assert list(field(api, "endpoints")) == []
    assert dict(field(api, "missing")) == {
        "entity.shop.app_user": "unknown_app_user",
        "entity.shop.price": "unknown_price",
        "entity.shop.product": "unknown_product",
    }

    # Second: title, max_body_bytes and a not_found code
    second = api_compiler.compile_api(
        {"title": "Shop API", "max_body_bytes": 10, "not_found": {"app_user": "unknown_user"}},
        manifest,
        "shop",
    )
    assert list(field(second, "issues")) == []
    api2 = field(second, "api")
    assert api2 is not None
    assert field(api2, "title") == "Shop API"
    assert field(api2, "max_body_bytes") == 10
    assert field(api2, "missing")["entity.shop.app_user"] == "unknown_user"

    # Third: references to no entity
    third = api_compiler.compile_api(
        {"not_found": {"nobody": "x"}, "current_user": {"entity": "ref('ghost')"}},
        manifest,
        "shop",
    )
    assert field(third, "api") is None
    issues = list(field(third, "issues"))
    assert len(issues) == 2
    by_pointer = {}
    for issue in issues:
        assert field(issue, "code") == "E401"
        by_pointer[field(issue, "pointer")] = field(issue, "message")
    assert set(by_pointer) == {"/api/not_found/nobody", "/api/current_user/entity"}
    assert "nobody" in by_pointer["/api/not_found/nobody"]
    assert "ghost" in by_pointer["/api/current_user/entity"]