# hotdocs-criterion: sha256:30781730e3153f273bc5388eb02eebc913f2265c2bcf63fb1730b48f3198aca3
"""CS-API-010: a user's orders of one category are capped by the settings.

Given, for each of a duckdb target and a postgres target, the app
When user 2 sends POST /products/atlas/orders, then /products/comet/orders,
  then /products/blue/orders
Then the answers are 201, 409 too_many (the settings allow one order of a
  book), and 201.
"""

import datetime
import importlib
import os
import sys
import uuid
from pathlib import Path

import pytest

import api_compiler  # noqa: F401
import api_types  # noqa: F401
import export_task
import fastapi_exporter  # noqa: F401
import fastapi_models  # noqa: F401
import fastapi_routes  # noqa: F401
import fastapi_runtime  # noqa: F401


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SHOP_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: app_user\n"
    "    columns:\n"
    "      - name: user_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "      - name: handle\n"
    "        type: string(40)\n"
    "        nullable: false\n"
    "        unique: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "        nullable: false\n"
    "        classification: pii\n"
    "      - name: is_operator\n"
    "        type: boolean\n"
    "        nullable: false\n"
    "    primary_key: [user_id]\n"
    "  - name: category\n"
    "    columns:\n"
    "      - name: code\n"
    "        type: string(20)\n"
    "        nullable: false\n"
    "      - name: name\n"
    "        type: string(100)\n"
    "        nullable: false\n"
    "    primary_key: [code]\n"
    "  - name: product\n"
    "    columns:\n"
    "      - name: product_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "      - name: slug\n"
    "        type: string(80)\n"
    "        nullable: false\n"
    "        unique: true\n"
    "      - name: name\n"
    "        type: string(200)\n"
    "        nullable: false\n"
    "      - name: category\n"
    "        type: string(20)\n"
    "        nullable: false\n"
    "        references: \"ref('category')\"\n"
    "      - name: stock\n"
    "        type: integer\n"
    "        nullable: false\n"
    "    primary_key: [product_id]\n"
    "  - name: price_reading\n"
    "    columns:\n"
    "      - name: product_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('product')\"\n"
    "      - name: reading_date\n"
    "        type: date\n"
    "        nullable: false\n"
    "      - name: price\n"
    "        type: decimal(10,0)\n"
    "        nullable: false\n"
    "    primary_key: [product_id, reading_date]\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: user_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('app_user')\"\n"
    "      - name: product_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('product')\"\n"
    "      - name: ordered_on\n"
    "        type: date\n"
    "        nullable: false\n"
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
    "    product = ctx.path['product']\n"
    "    user = ctx.user\n"
    "    orders = ctx.tables['orders']\n"
    "    products = ctx.tables['product']\n"
    "    conn = ctx.connection\n"
    "    rows = conn.execute(\n"
    "        sa.select(orders.c.user_id).where(\n"
    "            orders.c.product_id == product['product_id'])\n"
    "    ).fetchall()\n"
    "    if any(r[0] == user['user_id'] for r in rows):\n"
    "        raise ctx.refuse('already_ordered')\n"
    "    if len(rows) >= product['stock']:\n"
    "        raise SoldOut()\n"
    "    mine = conn.execute(\n"
    "        sa.select(sa.func.count()).select_from(\n"
    "            orders.join(products, orders.c.product_id == products.c.product_id)\n"
    "        ).where(orders.c.user_id == user['user_id'])\n"
    "        .where(products.c.category == product['category'])\n"
    "    ).scalar()\n"
    "    for limit in ctx.settings['limits']:\n"
    "        if limit['category'] == product['category']:\n"
    "            if mine >= limit['orders']:\n"
    "                raise ctx.refuse('too_many')\n"
    "    today = ctx.today()\n"
    "    conn.execute(orders.insert().values(\n"
    "        user_id=user['user_id'], product_id=product['product_id'],\n"
    "        ordered_on=today))\n"
    "    return {'user': user['handle'], 'product': product['slug'],\n"
    "            'ordered_on': today}\n"
    "\n"
    "\n"
    "def restock(ctx):\n"
    "    product = ctx.path['product']\n"
    "    products = ctx.tables['product']\n"
    "    new = product['stock'] + ctx.body['amount']\n"
    "    ctx.connection.execute(products.update().where(\n"
    "        products.c.product_id == product['product_id']).values(stock=new))\n"
    "    return {'product': product['slug'], 'stock': new}\n"
    "\n"
    "\n"
    "def clear_out(ctx):\n"
    "    product = ctx.path['product']\n"
    "    products = ctx.tables['product']\n"
    "    orders = ctx.tables['orders']\n"
    "    ctx.connection.execute(orders.delete().where(\n"
    "        orders.c.product_id == product['product_id']))\n"
    "    ctx.connection.execute(products.update().where(\n"
    "        products.c.product_id == product['product_id']).values(stock=0))\n"
    "    return {'product': product['slug'], 'stock': 0}\n"
    "\n"
    "\n"
    "def move_product(ctx):\n"
    "    product = ctx.path['product']\n"
    "    products = ctx.tables['product']\n"
    "    ctx.connection.execute(products.update().where(\n"
    "        products.c.product_id == product['product_id']).values(\n"
    "        category=ctx.body['category']))\n"
    "    return None\n"
    "\n"
    "\n"
    "def me(ctx):\n"
    "    if ctx.user is None:\n"
    "        return {'handle': None}\n"
    "    return {'handle': ctx.user['handle']}\n"
)


def _purge_modules():
    for name in list(sys.modules):
        if name == "shop_api" or name.startswith("shop_api.") or name == "shop_rules":
            del sys.modules[name]


def _sqlalchemy_url(dsn):
    if dsn.startswith("postgres://"):
        return "postgresql://" + dsn[len("postgres://"):]
    return dsn


@pytest.fixture(params=["duckdb", "postgres"])
def target(request, tmp_path):
    kind = request.param
    project = tmp_path / "project"
    project.mkdir()
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    schema = None
    if kind == "duckdb":
        db_path = str(project / "dev.duckdb")
        output = (
            "      type: duckdb\n"
            "      path: " + repr(db_path) + "\n"
            "      schema: main\n"
        )
        url = "duckdb:///" + db_path
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        schema = "cs_api_010_" + uuid.uuid4().hex[:12]
        output = (
            "      type: postgres\n"
            "      dsn: " + repr(dsn) + "\n"
            "      schema: " + schema + "\n"
        )
        url = _sqlalchemy_url(dsn)

    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n" + output
    )
    (project / "models").mkdir()
    (project / "models" / "shop.yml").write_text(SHOP_YML)
    (project / "models" / "api.yml").write_text(API_YML)
    (rules_dir / "shop_rules.py").write_text(SHOP_RULES)

    _purge_modules()
    sys.path.insert(0, str(rules_dir))
    sys.path.insert(0, str(project))
    try:
        yield {"kind": kind, "project": project, "url": url, "schema": schema}
    finally:
        for p in (str(project), str(rules_dir)):
            while p in sys.path:
                sys.path.remove(p)
        _purge_modules()
        if kind == "postgres":
            import sqlalchemy as sa

            engine = sa.create_engine(url)
            try:
                with engine.begin() as conn:
                    conn.execute(sa.text('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE'))
            finally:
                engine.dispose()


def _engine_options(target):
    if target["kind"] == "postgres":
        return {"connect_args": {"options": "-csearch_path=" + target["schema"]}}
    return None


def _deploy_and_seed(target):
    import sqlalchemy as sa

    tables_mod = importlib.import_module("shop_api.tables")
    options = _engine_options(target) or {}
    engine = sa.create_engine(target["url"], **options)
    try:
        if target["kind"] == "postgres":
            with engine.begin() as conn:
                conn.execute(sa.text('CREATE SCHEMA IF NOT EXISTS "' + target["schema"] + '"'))
        tables_mod.metadata.create_all(engine)
        t = tables_mod.TABLES
        with engine.begin() as conn:
            conn.execute(t["app_user"].insert(), [
                {"user_id": 1, "handle": "ada", "email": "ada@example.com", "is_operator": True},
                {"user_id": 2, "handle": "bo", "email": "bo@example.com", "is_operator": False},
            ])
            conn.execute(t["category"].insert(), [
                {"code": "book", "name": "Books"},
                {"code": "record", "name": "Records"},
            ])
            conn.execute(t["product"].insert(), [
                {"product_id": 1, "slug": "atlas", "name": "Atlas", "category": "book", "stock": 1},
                {"product_id": 2, "slug": "blue", "name": "Blue", "category": "record", "stock": 5},
                {"product_id": 3, "slug": "comet", "name": "Comet", "category": "book", "stock": 5},
            ])
            conn.execute(t["price_reading"].insert(), [
                {"product_id": 1, "reading_date": datetime.date(2026, 1, 1), "price": 10},
                {"product_id": 1, "reading_date": datetime.date(2026, 2, 1), "price": 12},
            ])
    finally:
        engine.dispose()


def test_cs_api_010_category_limit(target):
    from typing import Optional

    from fastapi import Header
    from fastapi.testclient import TestClient

    project = target["project"]
    code = export_task.main([
        "export", "fastapi", "--out", "shop_api",
        "--project-dir", str(project), "--profiles-dir", str(project),
    ])
    assert code == 0
    assert (project / "shop_api" / "app.py").is_file()

    _deploy_and_seed(target)

    app_mod = importlib.import_module("shop_api.app")

    def current_user(x_user: Optional[str] = Header(default=None, alias="X-User")):
        if x_user is None:
            return None
        return int(x_user)

    fixed = datetime.datetime(2026, 3, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)

    def clock():
        return fixed

    settings = {"limits": [
        {"category": "book", "orders": 1},
        {"category": "record", "orders": 2},
    ]}

    app = app_mod.create_app(
        target["url"],
        current_user=current_user,
        settings=settings,
        clock=clock,
        engine_options=_engine_options(target),
    )
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            headers = {"X-User": "2"}
            first = client.post("/products/atlas/orders", headers=headers)
            second = client.post("/products/comet/orders", headers=headers)
            third = client.post("/products/blue/orders", headers=headers)
    finally:
        app.state.engine.dispose()

    assert first.status_code == 201, first.text
    assert second.status_code == 409, second.text
    assert second.json().get("error") == "too_many", second.text
    assert third.status_code == 201, third.text