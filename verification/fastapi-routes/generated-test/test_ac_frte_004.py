# hotdocs-criterion: sha256:e3ea5307b3bb598ccd67c4c2ee19a8e109b103cef4cee4b4a44252033f4d9d31
"""AC-FRTE-004: list and get functions select the right rows in one bound statement."""

import datetime
import importlib
import importlib.util
import os
import re
import sys
import types
from pathlib import Path
from typing import Optional

import pytest
import sqlalchemy
from fastapi import Header
from fastapi.testclient import TestClient

import fastapi_routes


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


REQUIRED_ATTRS = {
    "api-types": ("api_from_dict", "api_to_dict"),
    "manifest-types": ("manifest_from_dict", "new_metadata"),
    "fastapi-models": ("models_source", "tables_source"),
    "fastapi-runtime": ("runtime_source",),
    "dialect-core": ("BaseDialect",),
}


def _has_attrs(module, slug):
    try:
        return all(hasattr(module, a) for a in REQUIRED_ATTRS[slug])
    except Exception:
        return False


def _loaded_module(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and _has_attrs(existing, slug):
        return existing
    for value in list(vars(fastapi_routes).values()):
        if isinstance(value, types.ModuleType) and _has_attrs(value, slug):
            return value
    for mod in list(sys.modules.values()):
        if not isinstance(mod, types.ModuleType):
            continue
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        try:
            p = Path(f)
        except Exception:
            continue
        if slug in (p.parent.name, p.parent.parent.name) and _has_attrs(mod, slug):
            return mod
    return None


def _module_file_in(base, slug):
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat.resolve()
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg.resolve()
    return None


def _roots():
    roots = []

    def add(p):
        try:
            p = Path(p).resolve()
        except Exception:
            return
        if p.is_dir() and p not in roots:
            roots.append(p)

    starts = [Path(os.getcwd())]
    try:
        starts.append(Path(fastapi_routes.__file__).resolve().parent)
    except Exception:
        pass
    for entry in sys.path:
        if entry:
            starts.append(Path(entry))
    for start in starts:
        try:
            start = start.resolve()
        except Exception:
            continue
        for p in [start] + list(start.parents):
            add(p)
    return roots


def _search_file(slug):
    roots = _roots()
    for p in roots:
        for base in (p / "gen" / slug, p / slug):
            found = _module_file_in(base, slug) if base.is_dir() else None
            if found is not None:
                return found
    # Bounded walk near the component and the working directory.
    skip = {".git", "node_modules", ".venv", "venv", "__pycache__", ".tox", ".mypy_cache"}
    walk_roots = []
    try:
        here = Path(fastapi_routes.__file__).resolve().parent
        walk_roots.extend([here] + list(here.parents)[:3])
    except Exception:
        pass
    cwd = Path(os.getcwd()).resolve()
    walk_roots.append(cwd)
    seen = set()
    for root in walk_roots:
        if root in seen or str(root) == root.anchor:
            continue
        seen.add(root)
        base_depth = len(root.parts)
        for dirpath, dirnames, _ in os.walk(root):
            d = Path(dirpath)
            depth = len(d.parts) - base_depth
            dirnames[:] = [n for n in dirnames if n not in skip and not n.startswith(".")]
            if depth >= 4:
                dirnames[:] = []
            if d.name == slug:
                found = _module_file_in(d, slug)
                if found is not None:
                    return found
    return None


def _prime_component_dependencies():
    # The component may load its dependencies lazily; a call triggers it.
    for fn_name in ("resources_source", "routes_source", "app_source"):
        fn = getattr(fastapi_routes, fn_name, None)
        if fn is None:
            continue
        try:
            fn(None, None)
        except Exception:
            pass


def load_dependency(slug):
    mod = _loaded_module(slug)
    if mod is not None:
        return mod
    path = _search_file(slug)
    if path is not None:
        return load_module(str(path), slug.replace("-", "_"))
    _prime_component_dependencies()
    mod = _loaded_module(slug)
    if mod is not None:
        return mod
    raise AssertionError("cannot locate dependency " + repr(slug))


def col(name, type_, nullable=True):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def node(name, columns, primary_key, unique_keys=None, foreign_keys=None):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "main", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key,
        "unique_keys": unique_keys or [], "foreign_keys": foreign_keys or [],
        "checks": [], "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/shop.yml",
    }


def current_user(x_user: Optional[str] = Header(default=None)):
    if x_user is None or x_user == "":
        return None
    return int(x_user)


PRODUCT_LOOKUP = {
    "entity": "entity.shop.product", "missing": "unknown_product",
    "columns": [{"column": "slug", "param": "product_slug"}],
}


def build_api_dict():
    return {
        "title": "shop",
        "user": {"entity": "entity.shop.app_user", "key": "user_id"},
        "max_body_bytes": 1048576,
        "missing": {
            "entity.shop.app_user": "unknown_user",
            "entity.shop.product": "unknown_product",
            "entity.shop.price": "unknown_price",
        },
        "shapes": [],
        "endpoints": [
            {
                "name": "list_product", "kind": "list", "method": "get",
                "path": "/products", "lookups": [], "access": "public", "guard": None,
                "entity": "entity.shop.product", "columns": ["slug", "kind"],
                "filters": ["kind"],
                "sort": [
                    {"column": "kind", "descending": True},
                    {"column": "product_id", "descending": False},
                ],
                "page_size": 2, "parent": None,
                "handler": None, "lock": None, "body": None, "query": [],
                "response": None, "status": 200, "refusals": {},
            },
            {
                "name": "get_product", "kind": "get", "method": "get",
                "path": "/products/{product_slug}", "lookups": [dict(PRODUCT_LOOKUP)],
                "access": "public", "guard": None,
                "entity": "entity.shop.product", "columns": ["slug", "kind"],
                "filters": [], "sort": [], "page_size": 50, "parent": None,
                "handler": None, "lock": None, "body": None, "query": [],
                "response": None, "status": 200, "refusals": {},
            },
            {
                "name": "list_price", "kind": "list", "method": "get",
                "path": "/products/{product_slug}/prices",
                "lookups": [dict(PRODUCT_LOOKUP)],
                "access": "public", "guard": None,
                "entity": "entity.shop.price", "columns": ["day", "amount"],
                "filters": [], "sort": [{"column": "day", "descending": True}],
                "page_size": 50, "parent": [["product_id", "product_id"]],
                "handler": None, "lock": None, "body": None, "query": [],
                "response": None, "status": 200, "refusals": {},
            },
        ],
    }


def build_manifest_dict(manifest_types, api_dict):
    app_user = node(
        "app_user",
        [col("user_id", "bigint", False), col("handle", "string(40)")],
        {"name": "pk_app_user", "columns": ["user_id"], "enforcement": "auto"},
    )
    product = node(
        "product",
        [
            col("product_id", "bigint", False),
            col("slug", "string(80)", False),
            col("name", "string(200)"),
            col("kind", "string(20)", True),
        ],
        {"name": "pk_product", "columns": ["product_id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_product_slug", "columns": ["slug"], "enforcement": "auto"}],
    )
    price = node(
        "price",
        [
            col("product_id", "bigint", False),
            col("day", "date", False),
            col("amount", "decimal(10,0)"),
        ],
        {"name": "pk_price", "columns": ["product_id", "day"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_price_product", "columns": ["product_id"],
            "ref_unique_id": "entity.shop.product", "referenced_columns": ["product_id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
    )
    return {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.app_user": app_user,
            "entity.shop.product": product,
            "entity.shop.price": price,
        },
        "api": api_dict,
    }


def _drop_shop_modules():
    for name in list(sys.modules):
        if name == "shop" or name.startswith("shop."):
            del sys.modules[name]


def _setup_shop(tmp_path_factory):
    fastapi_models = load_dependency("fastapi-models")
    fastapi_runtime = load_dependency("fastapi-runtime")
    manifest_types = load_dependency("manifest-types")
    api_types = load_dependency("api-types")
    dialect_core = load_dependency("dialect-core")

    api_dict = build_api_dict()
    api = api_types.api_from_dict(api_dict)
    manifest = manifest_types.manifest_from_dict(build_manifest_dict(manifest_types, api_dict))
    dialect = dialect_core.BaseDialect()

    root = tmp_path_factory.mktemp("frte004")
    pkg = root / "shop"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    sources = {
        "models.py": fastapi_models.models_source(api, manifest),
        "tables.py": fastapi_models.tables_source(api, manifest, dialect),
        "runtime.py": fastapi_runtime.runtime_source(),
        "resources.py": fastapi_routes.resources_source(api, manifest),
        "routes.py": fastapi_routes.routes_source(api, manifest),
        "app.py": fastapi_routes.app_source(api, manifest),
    }
    for name, text in sources.items():
        (pkg / name).write_text(text)
    return root


@pytest.fixture(scope="module")
def shop(tmp_path_factory):
    root = _setup_shop(tmp_path_factory)

    _drop_shop_modules()
    sys.path.insert(0, str(root))
    importlib.invalidate_caches()
    try:
        tables_mod = importlib.import_module("shop.tables")
        app_mod = importlib.import_module("shop.app")

        db_path = root / "shop.duckdb"
        url = "duckdb:///" + str(db_path)
        setup_engine = sqlalchemy.create_engine(url)
        try:
            tables_mod.metadata.create_all(setup_engine)
            product_t = tables_mod.TABLES["product"]
            price_t = tables_mod.TABLES["price"]
            with setup_engine.begin() as conn:
                conn.execute(product_t.insert(), [
                    {"product_id": 1, "slug": "a", "name": "A", "kind": "x"},
                    {"product_id": 2, "slug": "b", "name": "B", "kind": "y"},
                    {"product_id": 3, "slug": "c", "name": "C", "kind": None},
                    {"product_id": 4, "slug": "d", "name": "D", "kind": "x"},
                ])
                conn.execute(price_t.insert(), [
                    {"product_id": 1, "day": datetime.date(2026, 1, 1), "amount": 10},
                    {"product_id": 1, "day": datetime.date(2026, 1, 2), "amount": 12},
                    {"product_id": 2, "day": datetime.date(2026, 1, 3), "amount": 7},
                ])
        finally:
            setup_engine.dispose()

        app = app_mod.create_app(url, current_user=current_user)
        try:
            with TestClient(app) as client:
                yield app, client
        finally:
            app.state.engine.dispose()
    finally:
        if str(root) in sys.path:
            sys.path.remove(str(root))
        _drop_shop_modules()


def _slugs(resp):
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert isinstance(body, list)
    return [row["slug"] for row in body]


def test_list_product_pages_sort_and_filter(shop):
    _, client = shop
    resp = client.get("/products")
    assert resp.status_code == 200, resp.text
    assert resp.json() == [{"slug": "b", "kind": "y"}, {"slug": "a", "kind": "x"}]

    assert _slugs(client.get("/products", params={"limit": 4})) == ["b", "a", "d", "c"]
    assert _slugs(client.get("/products", params={"limit": 2, "offset": 2})) == ["d", "c"]
    assert _slugs(client.get("/products", params={"kind": "x"})) == ["a", "d"]

    resp = client.get("/products", params={"kind": "x' OR '1'='1"})
    assert resp.status_code == 200, resp.text
    assert resp.json() == []


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}, {"offset": -1}])
def test_list_product_bad_paging_is_422(shop, params):
    _, client = shop
    assert client.get("/products", params=params).status_code == 422


def test_get_product(shop):
    _, client = shop
    resp = client.get("/products/a")
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"slug": "a", "kind": "x"}


def test_list_price_under_parent(shop):
    _, client = shop
    resp = client.get("/products/a/prices")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body == [
        {"day": "2026-01-02", "amount": 12},
        {"day": "2026-01-01", "amount": 10},
    ]
    for row in body:
        assert isinstance(row["amount"], (int, float))
        assert not isinstance(row["amount"], bool)

    assert client.get("/products/none/prices").status_code == 404


class _Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, conn, cursor, statement, parameters, context, executemany):
        self.calls.append((statement, parameters))

    def selects(self):
        return [c for c in self.calls if c[0].lstrip().upper().startswith("SELECT")]


def _record(app, client, url, params=None):
    engine = app.state.engine
    rec = _Recorder()
    sqlalchemy.event.listen(engine, "before_cursor_execute", rec)
    try:
        resp = client.get(url, params=params)
    finally:
        sqlalchemy.event.remove(engine, "before_cursor_execute", rec)
    return resp, rec


def test_statements(shop):
    app, client = shop
    # Warm up so that any connect-time statements are already behind us.
    assert client.get("/products").status_code == 200

    resp, rec = _record(app, client, "/products")
    assert resp.status_code == 200, resp.text
    assert len(rec.selects()) == 1, rec.calls

    resp, rec = _record(
        app, client, "/products", params={"kind": "zqxv", "limit": 37, "offset": 19}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == []
    selects = rec.selects()
    assert len(selects) == 1, rec.calls
    text = selects[0][0]
    assert "zqxv" not in text
    assert re.search(r"\b37\b", text) is None
    assert re.search(r"\b19\b", text) is None

    resp, rec = _record(app, client, "/products/a")
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"slug": "a", "kind": "x"}
    assert len(rec.selects()) == 1, rec.calls