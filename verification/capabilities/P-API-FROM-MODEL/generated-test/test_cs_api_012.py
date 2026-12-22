# hotdocs-criterion: sha256:968c199d771c839e077bc73684759d0b0171b1c52baf0da7797cadc5e0236338
"""CS-API-012: a bound route whose write breaks a foreign key answers 422
with the referenced entity's missing-row code, and the earlier good write
stays.

Given a postgres target and the app
When POST /products/blue/category is sent as user 1 with
  {"category": "book"} and then with {"category": "none"}
Then the answers are 204, and 422 with the error "unknown_category", and
  blue is a book
"""

import datetime
import importlib
import json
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


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Project files
# ---------------------------------------------------------------------------

SHOP_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: app_user\n"
    "    columns:\n"
    "      - name: user_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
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
    "  - name: category\n"
    "    columns:\n"
    "      - name: code\n"
    "        type: string(20)\n"
    "        primary_key: true\n"
    "      - name: name\n"
    "        type: string(100)\n"
    "        nullable: false\n"
    "  - name: product\n"
    "    columns:\n"
    "      - name: product_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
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
    "  - name: price_reading\n"
    "    primary_key: [product_id, reading_date]\n"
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
    "  - name: orders\n"
    "    primary_key: [user_id, product_id]\n"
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

SHOP_RULES_PY = (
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
    "def _product(ctx):\n"
    "    return ctx.path['product']\n"
    "\n"
    "\n"
    "def order_product(ctx):\n"
    "    product = _product(ctx)\n"
    "    orders = ctx.tables['orders']\n"
    "    products = ctx.tables['product']\n"
    "    conn = ctx.connection\n"
    "    user_id = ctx.user['user_id']\n"
    "    mine = conn.execute(\n"
    "        sa.select(sa.func.count()).select_from(orders).where(\n"
    "            orders.c.product_id == product['product_id'],\n"
    "            orders.c.user_id == user_id,\n"
    "        )\n"
    "    ).scalar_one()\n"
    "    if mine:\n"
    "        raise ctx.refuse('already_ordered')\n"
    "    count = conn.execute(\n"
    "        sa.select(sa.func.count()).select_from(orders).where(\n"
    "            orders.c.product_id == product['product_id']\n"
    "        )\n"
    "    ).scalar_one()\n"
    "    if count >= product['stock']:\n"
    "        raise SoldOut()\n"
    "    in_category = conn.execute(\n"
    "        sa.select(sa.func.count())\n"
    "        .select_from(orders.join(products))\n"
    "        .where(\n"
    "            orders.c.user_id == user_id,\n"
    "            products.c.category == product['category'],\n"
    "        )\n"
    "    ).scalar_one()\n"
    "    for limit in (ctx.settings or {}).get('limits', []):\n"
    "        if limit['category'] == product['category'] and in_category >= limit['orders']:\n"
    "            raise ctx.refuse('too_many')\n"
    "    today = ctx.today()\n"
    "    conn.execute(\n"
    "        orders.insert().values(\n"
    "            user_id=user_id, product_id=product['product_id'], ordered_on=today\n"
    "        )\n"
    "    )\n"
    "    return {'user': ctx.user['handle'], 'product': product['slug'], 'ordered_on': today}\n"
    "\n"
    "\n"
    "def restock(ctx):\n"
    "    product = _product(ctx)\n"
    "    products = ctx.tables['product']\n"
    "    stock = product['stock'] + ctx.body['amount']\n"
    "    ctx.connection.execute(\n"
    "        products.update()\n"
    "        .where(products.c.product_id == product['product_id'])\n"
    "        .values(stock=stock)\n"
    "    )\n"
    "    return {'product': product['slug'], 'stock': stock}\n"
    "\n"
    "\n"
    "def clear_out(ctx):\n"
    "    product = _product(ctx)\n"
    "    orders = ctx.tables['orders']\n"
    "    products = ctx.tables['product']\n"
    "    ctx.connection.execute(\n"
    "        orders.delete().where(orders.c.product_id == product['product_id'])\n"
    "    )\n"
    "    ctx.connection.execute(\n"
    "        products.update()\n"
    "        .where(products.c.product_id == product['product_id'])\n"
    "        .values(stock=0)\n"
    "    )\n"
    "    return {'product': product['slug'], 'stock': 0}\n"
    "\n"
    "\n"
    "def move_product(ctx):\n"
    "    product = _product(ctx)\n"
    "    products = ctx.tables['product']\n"
    "    ctx.connection.execute(\n"
    "        products.update()\n"
    "        .where(products.c.product_id == product['product_id'])\n"
    "        .values(category=ctx.body['category'])\n"
    "    )\n"
    "    return None\n"
    "\n"
    "\n"
    "def me(ctx):\n"
    "    if ctx.user is None:\n"
    "        return {'handle': None}\n"
    "    return {'handle': ctx.user['handle']}\n"
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _postgres_driver():
    try:
        import psycopg  # noqa: F401

        return "postgresql+psycopg"
    except ImportError:
        pass
    try:
        import psycopg2  # noqa: F401

        return "postgresql+psycopg2"
    except ImportError:
        return None


def _sqlalchemy_url(dsn, schema):
    import sqlalchemy as sa
    from sqlalchemy.engine import make_url

    driver = _postgres_driver()
    if driver is None:
        pytest.skip("no PostgreSQL driver installed")
    if "://" in dsn:
        url = make_url(dsn)
        url = url.set(drivername=driver)
    else:
        parts = {}
        for item in dsn.split():
            if "=" in item:
                k, v = item.split("=", 1)
                parts[k.strip()] = v.strip().strip("'")
        port = parts.pop("port", None)
        url = sa.engine.URL.create(
            driver,
            username=parts.pop("user", None),
            password=parts.pop("password", None),
            host=parts.pop("host", None),
            port=int(port) if port else None,
            database=parts.pop("dbname", None),
            query=parts,
        )
    url = url.update_query_dict({"options": "-csearch_path=" + schema})
    return url


def _purge_modules(prefixes):
    for name in list(sys.modules):
        for prefix in prefixes:
            if name == prefix or name.startswith(prefix + "."):
                sys.modules.pop(name, None)
                break


def _write_project(project, rules_dir, dsn, schema):
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: pg\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(str(project / "dev.duckdb")) + "\n"
        "      schema: main\n"
        "    pg:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
    )
    (project / "profiles.yml").write_text(profiles)
    (project / "models" / "shop.yml").write_text(SHOP_YML)
    (project / "models" / "api.yml").write_text(API_YML)
    rules_dir.mkdir(parents=True)
    (rules_dir / "shop_rules.py").write_text(SHOP_RULES_PY)


def _seed(engine, tables):
    import sqlalchemy as sa

    app_user = tables["app_user"]
    category = tables["category"]
    product = tables["product"]
    price_reading = tables["price_reading"]
    with engine.begin() as conn:
        conn.execute(
            sa.insert(app_user),
            [
                {"user_id": 1, "handle": "ada", "email": "ada@example.test", "is_operator": True},
                {"user_id": 2, "handle": "bo", "email": "bo@example.test", "is_operator": False},
            ],
        )
        conn.execute(
            sa.insert(category),
            [{"code": "book", "name": "Book"}, {"code": "record", "name": "Record"}],
        )
        conn.execute(
            sa.insert(product),
            [
                {"product_id": 1, "slug": "atlas", "name": "Atlas", "category": "book", "stock": 1},
                {"product_id": 2, "slug": "blue", "name": "Blue", "category": "record", "stock": 5},
                {"product_id": 3, "slug": "comet", "name": "Comet", "category": "book", "stock": 5},
            ],
        )
        conn.execute(
            sa.insert(price_reading),
            [
                {"product_id": 1, "reading_date": datetime.date(2026, 1, 1), "price": 10},
                {"product_id": 1, "reading_date": datetime.date(2026, 2, 1), "price": 12},
            ],
        )


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------


@pytest.fixture
def postgres_app(tmp_path, capsys):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")

    import sqlalchemy as sa
    from fastapi import Request
    from fastapi.testclient import TestClient

    schema = "dmt_cs_api_012_" + uuid.uuid4().hex[:10]
    project = tmp_path / "project"
    rules_dir = tmp_path / "rules"
    _write_project(project, rules_dir, dsn, schema)

    url = _sqlalchemy_url(dsn, schema)
    url_text = url.render_as_string(hide_password=False)
    admin = sa.create_engine(url)
    with admin.begin() as conn:
        conn.execute(sa.text('CREATE SCHEMA "' + schema + '"'))

    added_paths = [str(rules_dir), str(project)]
    for p in added_paths:
        sys.path.insert(0, p)
    _purge_modules(["shop_api", "shop_rules"])

    app = None
    client = None
    try:
        code = export_task.main(
            [
                "export",
                "fastapi",
                "--out",
                str(project / "shop_api"),
                "--project-dir",
                str(project),
                "--profiles-dir",
                str(project),
            ]
        )
        out = capsys.readouterr()
        assert code == 0, "export failed: " + out.out + out.err
        assert (project / "shop_api" / "app.py").is_file()

        importlib.invalidate_caches()
        tables_module = importlib.import_module("shop_api.tables")
        app_module = importlib.import_module("shop_api.app")

        # Deploy the tables the generated package describes (the equivalent
        # of `dmt apply` for this scenario), then load the test data.
        tables_module.metadata.create_all(admin)
        _seed(admin, tables_module.TABLES)

        def current_user(request: Request):
            value = request.headers.get("X-User")
            return int(value) if value is not None else None

        def clock():
            return datetime.datetime(2026, 3, 1, 12, 0, tzinfo=datetime.timezone.utc)

        settings = {
            "limits": [
                {"category": "book", "orders": 1},
                {"category": "record", "orders": 2},
            ]
        }
        app = app_module.create_app(
            url_text, current_user=current_user, settings=settings, clock=clock
        )
        client = TestClient(app)
        yield {
            "client": client,
            "engine": admin,
            "tables": tables_module.TABLES,
        }
    finally:
        if client is not None:
            client.close()
        if app is not None:
            engine = getattr(app.state, "engine", None)
            if engine is not None:
                engine.dispose()
        with admin.begin() as conn:
            conn.execute(sa.text('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE'))
        admin.dispose()
        for p in added_paths:
            while p in sys.path:
                sys.path.remove(p)
        _purge_modules(["shop_api", "shop_rules"])


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------


def test_cs_api_012_move_product_refuses_unknown_category(postgres_app):
    import sqlalchemy as sa

    client = postgres_app["client"]

    first = client.post(
        "/products/blue/category",
        json={"category": "book"},
        headers={"X-User": "1"},
    )
    assert first.status_code == 204, first.text

    second = client.post(
        "/products/blue/category",
        json={"category": "none"},
        headers={"X-User": "1"},
    )
    assert second.status_code == 422, second.text
    body = second.json()
    assert field(body, "error") == "unknown_category", body

    product = postgres_app["tables"]["product"]
    with postgres_app["engine"].connect() as conn:
        category = conn.execute(
            sa.select(product.c.category).where(product.c.slug == "blue")
        ).scalar_one()
    assert category == "book"

    shown = client.get("/products/blue")
    assert shown.status_code == 200, shown.text
    assert field(shown.json(), "category") == "book"