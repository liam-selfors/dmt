# hotdocs-criterion: sha256:f5430b335373ed494805b87e7270508b3862f26fb6b536e16985f4edd2338505
"""CS-API-005: ten users order the last atlas at the same time on postgres.

Given a postgres target and the app, with ten more users
When all ten send POST /products/atlas/orders at the same time
Then exactly one answer is 201, the other nine are 409 sold_out, and the
  orders table holds one row
"""

import importlib
import importlib.util
import json
import os
import shutil
import sys
import threading
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

import api_compiler
import api_types
import export_task
import fastapi_exporter
import fastapi_models
import fastapi_routes
import fastapi_runtime


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def gen_dir():
    for p in Path(api_compiler.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return None


def load_component(slug):
    gen = gen_dir()
    if gen is None:
        return None
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return None
    if module_name in sys.modules:
        existing = sys.modules[module_name]
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def sqlalchemy_url(dsn):
    if importlib.util.find_spec("psycopg") is not None:
        driver = "psycopg"
    else:
        driver = "psycopg2"
    if "://" in dsn:
        scheme, rest = dsn.split("://", 1)
        if "+" in scheme:
            return dsn
        return "postgresql+" + driver + "://" + rest
    from sqlalchemy.engine import URL

    parts = {}
    for item in dsn.split():
        if "=" in item:
            k, v = item.split("=", 1)
            parts[k.strip()] = v.strip().strip("'")
    url = URL.create(
        "postgresql+" + driver,
        username=parts.get("user"),
        password=parts.get("password"),
        host=parts.get("host"),
        port=int(parts["port"]) if parts.get("port") else None,
        database=parts.get("dbname"),
    )
    return url.render_as_string(hide_password=False)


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
    "    def __init__(self):\n"
    "        super().__init__('sold_out')\n"
    "        self.code = 'sold_out'\n"
    "\n"
    "\n"
    "def is_operator(user):\n"
    "    return user['is_operator']\n"
    "\n"
    "\n"
    "def order_product(ctx):\n"
    "    orders = ctx.tables['orders']\n"
    "    product_t = ctx.tables['product']\n"
    "    product = ctx.path['product']\n"
    "    user = ctx.user\n"
    "    conn = ctx.connection\n"
    "    mine = conn.execute(\n"
    "        sa.select(sa.func.count()).select_from(orders).where(\n"
    "            orders.c.product_id == product['product_id'],\n"
    "            orders.c.user_id == user['user_id'],\n"
    "        )\n"
    "    ).scalar()\n"
    "    if mine:\n"
    "        raise ctx.refuse('already_ordered')\n"
    "    count = conn.execute(\n"
    "        sa.select(sa.func.count()).select_from(orders).where(\n"
    "            orders.c.product_id == product['product_id']\n"
    "        )\n"
    "    ).scalar()\n"
    "    if count >= product['stock']:\n"
    "        raise SoldOut()\n"
    "    limit = None\n"
    "    for item in ctx.settings['limits']:\n"
    "        if item['category'] == product['category']:\n"
    "            limit = item['orders']\n"
    "    if limit is not None:\n"
    "        in_category = conn.execute(\n"
    "            sa.select(sa.func.count()).select_from(\n"
    "                orders.join(product_t, orders.c.product_id == product_t.c.product_id)\n"
    "            ).where(\n"
    "                orders.c.user_id == user['user_id'],\n"
    "                product_t.c.category == product['category'],\n"
    "            )\n"
    "        ).scalar()\n"
    "        if in_category >= limit:\n"
    "            raise ctx.refuse('too_many')\n"
    "    today = ctx.today()\n"
    "    conn.execute(orders.insert().values(\n"
    "        user_id=user['user_id'], product_id=product['product_id'], ordered_on=today))\n"
    "    return {'user': user['handle'], 'product': product['slug'], 'ordered_on': today}\n"
    "\n"
    "\n"
    "def restock(ctx):\n"
    "    product_t = ctx.tables['product']\n"
    "    product = ctx.path['product']\n"
    "    new = product['stock'] + ctx.body['amount']\n"
    "    ctx.connection.execute(product_t.update().where(\n"
    "        product_t.c.product_id == product['product_id']).values(stock=new))\n"
    "    return {'product': product['slug'], 'stock': new}\n"
    "\n"
    "\n"
    "def clear_out(ctx):\n"
    "    orders = ctx.tables['orders']\n"
    "    product_t = ctx.tables['product']\n"
    "    product = ctx.path['product']\n"
    "    ctx.connection.execute(orders.delete().where(\n"
    "        orders.c.product_id == product['product_id']))\n"
    "    ctx.connection.execute(product_t.update().where(\n"
    "        product_t.c.product_id == product['product_id']).values(stock=0))\n"
    "    return {'product': product['slug'], 'stock': 0}\n"
    "\n"
    "\n"
    "def move_product(ctx):\n"
    "    product_t = ctx.tables['product']\n"
    "    product = ctx.path['product']\n"
    "    ctx.connection.execute(product_t.update().where(\n"
    "        product_t.c.product_id == product['product_id']).values(\n"
    "        category=ctx.body['category']))\n"
    "    return None\n"
    "\n"
    "\n"
    "def me(ctx):\n"
    "    if ctx.user is None:\n"
    "        return {'handle': None}\n"
    "    return {'handle': ctx.user['handle']}\n"
)


def _forget_modules(prefixes):
    for name in list(sys.modules):
        for prefix in prefixes:
            if name == prefix or name.startswith(prefix + "."):
                sys.modules.pop(name, None)


def test_cs_api_005_ten_concurrent_orders_one_wins(tmp_path):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")

    import sqlalchemy as sa
    from fastapi import Request
    from fastapi.testclient import TestClient

    schema = "cs_api_005_" + uuid.uuid4().hex[:10]
    project = tmp_path / "project"
    project.mkdir()
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
    )
    (project / "models").mkdir()
    (project / "models" / "shop.yml").write_text(SHOP_YML)
    (project / "models" / "api.yml").write_text(API_YML)
    (rules_dir / "shop_rules.py").write_text(SHOP_RULES)

    url = sqlalchemy_url(dsn)
    admin = sa.create_engine(url)
    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    _forget_modules(["shop_rules", "shop_api"])
    sys.path.insert(0, str(rules_dir))
    sys.path.insert(0, str(project))
    app = None
    try:
        code = export_task.main(
            ["export", "fastapi", "--out", str(project / "shop_api")] + common
        )
        assert code == 0
        assert (project / "shop_api" / "app.py").is_file()

        tables_mod = importlib.import_module("shop_api.tables")
        app_mod = importlib.import_module("shop_api.app")

        # dmt apply, when the apply component is available; else create
        # the same tables from the generated metadata.
        applied = False
        apply_mod = load_component("apply-task")
        if apply_mod is not None and hasattr(apply_mod, "main"):
            try:
                applied = apply_mod.main(["apply"] + common) == 0
            except Exception:
                applied = False
        if not applied:
            with admin.begin() as conn:
                conn.execute(sa.text('CREATE SCHEMA IF NOT EXISTS "' + schema + '"'))
            tables_mod.metadata.create_all(admin)

        T = tables_mod.TABLES
        users = [
            {"user_id": 1, "handle": "ada", "email": "ada@example.com", "is_operator": True},
            {"user_id": 2, "handle": "bo", "email": "bo@example.com", "is_operator": False},
        ]
        ten = list(range(3, 13))
        for uid in ten:
            users.append({
                "user_id": uid,
                "handle": "user" + str(uid),
                "email": "user" + str(uid) + "@example.com",
                "is_operator": False,
            })
        with admin.begin() as conn:
            conn.execute(T["app_user"].insert(), users)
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

        def current_user(request: Request):
            value = request.headers.get("X-User")
            return int(value) if value else None

        def clock():
            return datetime(2026, 3, 1, 12, 0, 0, tzinfo=timezone.utc)

        settings = {"limits": [
            {"category": "book", "orders": 1},
            {"category": "record", "orders": 2},
        ]}
        app = app_mod.create_app(
            url, current_user=current_user, settings=settings, clock=clock
        )

        results = []
        errors = []
        lock = threading.Lock()
        barrier = threading.Barrier(len(ten))

        with TestClient(app, raise_server_exceptions=False) as client:
            def send(uid):
                try:
                    barrier.wait(timeout=30)
                    r = client.post(
                        "/products/atlas/orders", headers={"X-User": str(uid)}
                    )
                    try:
                        body = r.json()
                    except Exception:
                        body = r.text
                    with lock:
                        results.append((uid, r.status_code, body))
                except Exception as exc:  # pragma: no cover - reported below
                    with lock:
                        errors.append(repr(exc))

            threads = [threading.Thread(target=send, args=(uid,)) for uid in ten]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=120)

        assert errors == []
        assert len(results) == 10

        created = [r for r in results if r[1] == 201]
        refused = [r for r in results if r[1] != 201]
        assert len(created) == 1, results
        assert len(refused) == 9, results
        for uid, status, body in refused:
            assert status == 409, results
            assert isinstance(body, dict), results
            assert field(body, "error") == "sold_out", results

        winner_body = created[0][2]
        assert field(winner_body, "product") == "atlas"
        assert field(winner_body, "user") == "user" + str(created[0][0])

        with admin.connect() as conn:
            count = conn.execute(
                sa.select(sa.func.count()).select_from(T["orders"])
            ).scalar()
        assert count == 1
    finally:
        if app is not None:
            try:
                app.state.engine.dispose()
            except Exception:
                pass
        try:
            with admin.begin() as conn:
                conn.execute(sa.text('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE'))
        finally:
            admin.dispose()
            for p in (str(project), str(rules_dir)):
                while p in sys.path:
                    sys.path.remove(p)
            _forget_modules(["shop_rules", "shop_api"])
            shutil.rmtree(str(project / "shop_api"), ignore_errors=True)