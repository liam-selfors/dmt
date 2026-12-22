# hotdocs-criterion: sha256:676532044f5a867a7176c0c2aaeb697b7f6672c3b062c623cf5b03d33f31b459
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


def load_dependency(slug):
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


def col(name, type_, nullable=True, classification=None, accepted_values=None):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": classification,
        "tags": [], "accepted_values": accepted_values, "meta": {},
        "renamed_from": None,
    }


def node(name, columns, primary_key, unique_keys=(), foreign_keys=()):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": None,
        "source_name": None, "description": "", "subject_area": None,
        "tags": [], "owner": None, "meta": {}, "columns": columns,
        "primary_key": {"name": "pk_" + name, "columns": primary_key,
                        "enforcement": "auto"},
        "unique_keys": [
            {"name": "uq_" + name + "_" + "_".join(cols), "columns": cols,
             "enforcement": "auto"} for cols in unique_keys
        ],
        "foreign_keys": list(foreign_keys), "checks": [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": None,
    }


def shop_manifest():
    mt = load_dependency("manifest-types")
    nodes = {
        "entity.shop.app_user": node(
            "app_user",
            [col("user_id", "bigint", nullable=False),
             col("handle", "string(40)"),
             col("email", "string(320)", classification="pii"),
             col("is_admin", "boolean")],
            ["user_id"], unique_keys=[["handle"], ["email"]]),
        "entity.shop.price": node(
            "price",
            [col("product_id", "bigint", nullable=False),
             col("day", "date", nullable=False),
             col("amount", "decimal(10,0)")],
            ["product_id", "day"],
            foreign_keys=[{
                "name": "fk_price_product", "columns": ["product_id"],
                "ref_unique_id": "entity.shop.product",
                "referenced_columns": ["product_id"],
                "on_delete": "no_action", "on_update": "no_action",
                "cardinality": "many_to_one", "optional": False,
                "enforcement": "auto"}]),
        "entity.shop.product": node(
            "product",
            [col("product_id", "bigint", nullable=False),
             col("slug", "string(80)"),
             col("name", "string(200)"),
             col("kind", "string(20)", accepted_values=["book", "record"])],
            ["product_id"], unique_keys=[["slug"]]),
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


def resource(list_op=None, key=None, columns=None):
    r = {
        "entity": "ref('app_user')",
        "path": "/users",
        "access": "public",
        "operations": {"list": list_op if list_op is not None else {}, "get": {}},
    }
    if key is not None:
        r["key"] = key
    if columns is not None:
        r["columns"] = columns
    return r


def compile_section(section):
    return api_compiler.compile_api(section, shop_manifest(), "shop")


def issues_of(result):
    return list(field(result, "issues"))


def find_e408(result, pointer):
    return [i for i in issues_of(result)
            if field(i, "code") == "E408" and field(i, "pointer") == pointer]


def describe(result):
    return [(field(i, "code"), field(i, "pointer"), field(i, "message"))
            for i in issues_of(result)]


def test_filter_on_unreturned_column_gives_e408():
    result = compile_section({"resources": [resource(list_op={"filters": ["email"]})]})
    hits = find_e408(result, "/api/resources/0/operations/list/filters/0")
    assert hits, describe(result)
    assert any("email" in field(i, "message") for i in hits)
    assert field(result, "api") is None


def test_classified_key_not_returned_gives_e408():
    result = compile_section({"resources": [resource(key="email")]})
    hits = find_e408(result, "/api/resources/0/key")
    assert hits, describe(result)
    assert any("email" in field(i, "message") for i in hits)
    assert field(result, "api") is None


def test_classified_key_returned_gives_no_issue():
    result = compile_section(
        {"resources": [resource(key="email", columns=["handle", "email"])]})
    assert issues_of(result) == [], describe(result)
    assert field(result, "api") is not None


def test_sort_on_unreturned_column_gives_e408():
    result = compile_section(
        {"resources": [resource(list_op={"sort": ["is_admin"]}, columns=["handle"])]})
    hits = find_e408(result, "/api/resources/0/operations/list/sort/0")
    assert hits, describe(result)
    assert any("is_admin" in field(i, "message") for i in hits)
    assert field(result, "api") is None


def test_default_sort_by_primary_key_is_not_reported():
    result = compile_section({"resources": [resource(columns=["handle"])]})
    assert issues_of(result) == [], describe(result)
    api = field(result, "api")
    assert api is not None
    lists = [e for e in field(api, "endpoints") if field(e, "kind") == "list"]
    assert lists
    for e in lists:
        sort = list(field(e, "sort"))
        assert sort
        assert [field(s, "column") for s in sort][-1] == "user_id"
        assert "user_id" not in list(field(e, "columns"))


def route():
    return {
        "name": "user_by_mail",
        "method": "get",
        "path": "/by-mail/{app_user.email}",
        "handler": "shop_handlers:user_by_mail",
        "access": "public",
    }


def test_route_path_on_unreturned_classified_column_gives_e408():
    result = compile_section({"routes": [route()]})
    hits = find_e408(result, "/api/routes/0/path")
    assert hits, describe(result)
    assert any("email" in field(i, "message") for i in hits)
    assert field(result, "api") is None


def test_route_path_with_resource_returning_column_gives_no_issue():
    result = compile_section({
        "resources": [resource(columns=["handle", "email"])],
        "routes": [route()],
    })
    assert issues_of(result) == [], describe(result)
    assert field(result, "api") is not None