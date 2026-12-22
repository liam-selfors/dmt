# hotdocs-criterion: sha256:4784cb2300a7d21bf037ab02421a3aef3bc505f31fed6a7f223b9c79bb96c96a
"""CS-API-002: GET /users/<handle> serves a user without its pii column,
and an unknown handle is 404 {"error": "unknown_user"}, on duckdb and
postgres targets."""

import importlib
import importlib.util
import os
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

import pytest

import api_compiler
import api_types
import export_task
import fastapi_exporter
import fastapi_models
import fastapi_routes
import fastapi_runtime


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SHOP_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: app_user\n"
    "    columns:\n"
    "      - {name: user_id, type: bigint}\n"
    "      - {name: handle, type: string(40), nullable: false, unique: true}\n"
    "      - {name: email, type: string(320), nullable: false, classification: pii}\n"
    "      - {name: is_operator, type: boolean, nullable: false}\n"
    "    primary_key: [user_id]\n"
    "  - name: category\n"
    "    columns:\n"
    "      - {name: code, type: string(20)}\n"
    "      - {name: name, type: string(100), nullable: false}\n"
    "    primary_key: [code]\n"
    "  - name: product\n"
    "    columns:\n"
    "      - {name: product_id, type: bigint}\n"
    "      - {name: slug, type: string(80), nullable: false, unique: true}\n"
    "      - {name: name, type: string(200), nullable: false}\n"
    "      - {name: category, type: string(20), nullable: false, references: \"ref('category')\"}\n"
    "      - {name: stock, type: integer, nullable: false}\n"
    "    primary_key: [product_id]\n"
    "  - name: price_reading\n"
    "    columns:\n"
    "      - {name: product_id, type: bigint, nullable: false, references: \"ref('product')\"}\n"
    "      - {name: reading_date, type: date, nullable: false}\n"
    "      - {name: price, type: 'decimal(10,0)', nullable: false}\n"
    "    primary_key: [product_id, reading_date]\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - {name: user_id, type: bigint, nullable: false, references: \"ref('app_user')\"}\n"
    "      - {name: product_id, type: bigint, nullable: false, references: \"ref('product')\"}\n"
    "      - {name: ordered_on, type: date, nullable: false}\n"
    "    primary_key: [user_id, product_id]\n"
)

API_YML = (
    "version: 1\n"
    "api:\n"
    "  current_user: {entity: \"ref('app_user')\"}\n"
    "  not_found: {app_user: unknown_user}\n"
    "  resources:\n"
    "    - entity: ref('product')\n"
    "      path: /products\n"
    "      key: slug\n"
    "      columns: [slug, name, category]\n"
    "      access: public\n"
    "      operations: {list: {filters: [category], sort: [slug]}, get: {}}\n"
    "    - entity: ref('category')\n"
    "      path: /categories\n"
    "      access: public\n"
    "      operations: {list: {}}\n"
    "    - entity: ref('price_reading')\n"
    "      path: \"/products/{product.slug}/prices\"\n"
    "      columns: [price, reading_date]\n"
    "      access: public\n"
    "      operations: {list: {sort: [-reading_date]}}\n"
    "    - entity: ref('app_user')\n"
    "      path: /users\n"
    "      key: handle\n"
    "      access: public\n"
    "      operations: {get: {}}\n"
    "  routes:\n"
    "    - name: order_product\n"
    "      method: post\n"
    "      path: \"/products/{product.slug}/orders\"\n"
    "      handler: \"shop_rules:order_product\"\n"
    "      lock: ref('orders')\n"
    "      response: Order\n"
    "      status: 201\n"
    "      refusals: {sold_out: 409, already_ordered: 409, too_many: 409}\n"
    "    - name: clear_out\n"
    "      method: post\n"
    "      path: \"/products/{product.slug}/clear-out\"\n"
    "      handler: \"shop_rules:clear_out\"\n"
    "      guard: \"shop_rules:is_operator\"\n"
    "      lock: ref('orders')\n"
    "      response: Stock\n"
    "    - name: move_product\n"
    "      method: post\n"
    "      path: \"/products/{product.slug}/category\"\n"
    "      handler: \"shop_rules:move_product\"\n"
    "      guard: \"shop_rules:is_operator\"\n"
    "      body: Move\n"
    "    - name: me\n"
    "      method: get\n"
    "      path: /me\n"
    "      handler: \"shop_rules:me\"\n"
    "      access: public\n"
    "      response: Me\n"
    "    - name: restock\n"
    "      method: post\n"
    "      path: \"/products/{product.slug}/stock\"\n"
    "      handler: \"shop_rules:restock\"\n"
    "      guard: \"shop_rules:is_operator\"\n"
    "      body: Restock\n"
    "      response: Stock\n"
    "  shapes:\n"
    "    Order: {user: string, product: string, ordered_on: date}\n"
    "    Restock: {amount: {type: integer, min: 1, max: 100}}\n"
    "    Stock: {product: string, stock: integer}\n"
    "    Move: {category: string(20)}\n"
    "    Me: {handle: {type: string, nullable: true}}\n"
)

SHOP_RULES = (
    "import sqlalchemy as sa\n"
    "\n"
    "\n"
    "class SoldOut(Exception):\n"
    "    code = 'sold_out'\n"
    "\n"
    "\n"
    "def is_operator(user):\n"
    "    return user['is_operator']\n"
    "\n"
    "\n"
    "def _product(ctx):\n"
    "    return ctx.path['product']\n"
    "\n"
    "\n"
    "def order_product(ctx):\n"
    "    orders = ctx.tables['orders']\n"
    "    product = ctx.tables['product']\n"
    "    p = _product(ctx)\n"
    "    uid = ctx.user['user_id']\n"
    "    conn = ctx.connection\n"
    "    rows = conn.execute(sa.select(orders.c.user_id).where(orders.c.product_id == p['product_id'])).all()\n"
    "    if any(r[0] == uid for r in rows):\n"
    "        raise ctx.refuse('already_ordered')\n"
    "    if len(rows) >= p['stock']:\n"
    "        raise SoldOut('sold out')\n"
    "    n = conn.execute(sa.select(sa.func.count()).select_from(orders.join(product)).where(orders.c.user_id == uid, product.c.category == p['category'])).scalar()\n"
    "    for limit in ctx.settings['limits']:\n"
    "        if limit['category'] == p['category'] and n >= limit['orders']:\n"
    "            raise ctx.refuse('too_many')\n"
    "    today = ctx.today()\n"
    "    conn.execute(orders.insert().values(user_id=uid, product_id=p['product_id'], ordered_on=today))\n"
    "    return {'user': ctx.user['handle'], 'product': p['slug'], 'ordered_on': today}\n"
    "\n"
    "\n"
    "def restock(ctx):\n"
    "    product = ctx.tables['product']\n"
    "    p = _product(ctx)\n"
    "    stock = p['stock'] + ctx.body['amount']\n"
    "    ctx.connection.execute(product.update().where(product.c.product_id == p['product_id']).values(stock=stock))\n"
    "    return {'product': p['slug'], 'stock': stock}\n"
    "\n"
    "\n"
    "def clear_out(ctx):\n"
    "    product = ctx.tables['product']\n"
    "    orders = ctx.tables['orders']\n"
    "    p = _product(ctx)\n"
    "    ctx.connection.execute(orders.delete().where(orders.c.product_id == p['product_id']))\n"
    "    ctx.connection.execute(product.update().where(product.c.product_id == p['product_id']).values(stock=0))\n"
    "    return {'product': p['slug'], 'stock': 0}\n"
    "\n"
    "\n"
    "def move_product(ctx):\n"
    "    product = ctx.tables['product']\n"
    "    p = _product(ctx)\n"
    "    ctx.connection.execute(product.update().where(product.c.product_id == p['product_id']).values(category=ctx.body['category']))\n"
    "    return None\n"
    "\n"
    "\n"
    "def me(ctx):\n"
    "    if ctx.user is None:\n"
    "        return {'handle': None}\n"
    "    return {'handle': ctx.user['handle']}\n"
)


def _purge(prefixes):
    for name in list(sys.modules):
        for prefix in prefixes:
            if name == prefix or name.startswith(prefix + "."):
                sys.modules.pop(name, None)


def _sqlalchemy_postgres_url(dsn):
    url = dsn
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        try:
            import psycopg2  # noqa: F401
        except ImportError:
            try:
                import psycopg  # noqa: F401
                url = "postgresql+psycopg://" + url[len("postgresql://"):]
            except ImportError:
                pass
    return url


def _find_apply_main():
    gen = next((p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen"), None)
    if gen is None:
        return None
    base = gen / "apply-task"
    flat = base / "apply_task.py"
    pkg = base / "apply_task" / "__init__.py"
    if flat.is_file():
        return load_module(str(flat), "apply_task").main
    if pkg.is_file():
        return load_module(str(pkg), "apply_task").main
    return None


def _current_user_dependency():
    from fastapi import Header

    def current_user(x_user: Optional[str] = Header(default=None)):
        if x_user is None or x_user == "":
            return None
        return int(x_user)

    return current_user


def _clock():
    return datetime(2026, 3, 14, 12, 0, 0, tzinfo=timezone.utc)


SETTINGS = {"limits": [{"category": "book", "orders": 1}, {"category": "record", "orders": 2}]}


def _build_app(tmp_path, kind):
    import sqlalchemy as sa

    project = tmp_path / "project"
    project.mkdir()
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    (rules_dir / "shop_rules.py").write_text(SHOP_RULES)

    schema_name = None
    if kind == "duckdb":
        db_path = str(project / "dev.duckdb")
        output = "    dev: {type: duckdb, path: " + repr(db_path) + ", schema: main}\n"
        url = "duckdb:///" + db_path
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        schema_name = "dmt_t_" + uuid.uuid4().hex[:12]
        output = ("    dev: {type: postgres, dsn: " + repr(dsn) + ", schema: "
                  + repr(schema_name) + "}\n")
        url = _sqlalchemy_postgres_url(dsn)

    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "profiles.yml").write_text("shop:\n  target: dev\n  outputs:\n" + output)
    (project / "models").mkdir()
    (project / "models" / "shop.yml").write_text(SHOP_YML)
    (project / "models" / "api.yml").write_text(API_YML)

    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    cleanup = {"engine": None, "url": url, "schema": schema_name, "paths": []}

    if schema_name is not None:
        admin = sa.create_engine(url)
        with admin.begin() as conn:
            conn.execute(sa.text('CREATE SCHEMA IF NOT EXISTS "' + schema_name + '"'))
        admin.dispose()

    out_dir = str(project / "shop_api")
    code = export_task.main(["export", "fastapi", "--out", out_dir] + common)
    assert code == 0

    _purge(["shop_api", "shop_rules"])
    sys.path.insert(0, str(rules_dir))
    sys.path.insert(0, str(project))
    cleanup["paths"] = [str(rules_dir), str(project)]

    tables_mod = importlib.import_module("shop_api.tables")

    apply_main = _find_apply_main()
    if apply_main is not None:
        assert apply_main(["apply"] + common) == 0
    else:
        engine0 = sa.create_engine(url)
        with engine0.begin() as conn:
            tables_mod.metadata.create_all(conn)
        engine0.dispose()

    app_mod = importlib.import_module("shop_api.app")
    app = app_mod.create_app(
        url,
        current_user=_current_user_dependency(),
        settings=SETTINGS,
        clock=_clock,
    )
    engine = app.state.engine
    cleanup["engine"] = engine

    T = tables_mod.TABLES
    with engine.begin() as conn:
        conn.execute(T["app_user"].insert(), [
            {"user_id": 1, "handle": "ada", "email": "ada@example.com", "is_operator": True},
            {"user_id": 2, "handle": "bo", "email": "bo@example.com", "is_operator": False},
        ])
        conn.execute(T["category"].insert(), [
            {"code": "book", "name": "Books"},
            {"code": "record", "name": "Records"},
        ])
        conn.execute(T["product"].insert(), [
            {"product_id": 1, "slug": "atlas", "name": "Atlas", "category": "book", "stock": 1},
            {"product_id": 2, "slug": "blue", "name": "Blue", "category": "record", "stock": 5},
            {"product_id": 3, "slug": "comet", "name": "Comet", "category": "book", "stock": 5},
        ])
        conn.execute(T["price_reading"].insert(), [
            {"product_id": 1, "reading_date": date(2026, 1, 1), "price": 10},
            {"product_id": 1, "reading_date": date(2026, 2, 1), "price": 12},
        ])
    return app, cleanup


def _teardown(cleanup):
    import sqlalchemy as sa

    if cleanup.get("engine") is not None:
        cleanup["engine"].dispose()
    if cleanup.get("schema"):
        admin = sa.create_engine(cleanup["url"])
        with admin.begin() as conn:
            conn.execute(sa.text('DROP SCHEMA IF EXISTS "' + cleanup["schema"] + '" CASCADE'))
        admin.dispose()
    for p in cleanup.get("paths", []):
        while p in sys.path:
            sys.path.remove(p)
    _purge(["shop_api", "shop_rules"])


@pytest.mark.parametrize("kind", ["duckdb", "postgres"])
def test_cs_api_002_user_get_hides_pii_and_unknown_is_404(tmp_path, kind):
    from fastapi.testclient import TestClient

    cleanup = {}
    try:
        app, cleanup = _build_app(tmp_path, kind)
        client = TestClient(app)

        first = client.get("/users/bo")
        assert first.status_code == 200, first.text
        body = first.json()
        assert isinstance(body, dict)
        assert set(body.keys()) == {"user_id", "handle", "is_operator"}
        assert "email" not in body
        assert body["user_id"] == 2
        assert body["handle"] == "bo"
        assert body["is_operator"] is False

        second = client.get("/users/nobody")
        assert second.status_code == 404, second.text
        assert second.json() == {"error": "unknown_user"}
    finally:
        if cleanup:
            _teardown(cleanup)
        else:
            _purge(["shop_api", "shop_rules"])