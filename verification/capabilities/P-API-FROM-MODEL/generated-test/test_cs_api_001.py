# hotdocs-criterion: sha256:7eea99ad7d2a4135569d8c2a14a03dfff1f67ff7df17bf5ac4e9616568413c09
"""CS-API-001: the generated app serves the public table routes of the model.

Given, for each of a duckdb target and a postgres target, the app, the
requests GET /products, /products?category=record, /products?limit=1&offset=1,
/products/atlas, /products/atlas/prices, /products/none,
/products/none/prices and /categories without a user answer as the
criterion's Then clause says.
"""

import datetime
import importlib
import importlib.util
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


# ---------------------------------------------------------------------------
# helpers


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    for p in Path(export_task.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return None


def _load_apply_task():
    gen = _gen_dir()
    if gen is None:
        return None
    base = gen / "apply-task"
    flat = base / "apply_task.py"
    pkg = base / "apply_task" / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return None
    existing = sys.modules.get("apply_task")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(path, "apply_task")


def _sa_url(dsn):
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


def _purge_modules():
    for name in list(sys.modules):
        if name == "shop_api" or name.startswith("shop_api.") or name == "shop_rules":
            del sys.modules[name]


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
    "def _count(conn, stmt):\n"
    "    return conn.execute(stmt).scalar_one()\n"
    "\n"
    "\n"
    "def order_product(ctx):\n"
    "    orders = ctx.tables['orders']\n"
    "    product = ctx.tables['product']\n"
    "    p = ctx.path['product']\n"
    "    u = ctx.user\n"
    "    conn = ctx.connection\n"
    "    mine = _count(conn, sa.select(sa.func.count()).select_from(orders).where(\n"
    "        orders.c.product_id == p['product_id'], orders.c.user_id == u['user_id']))\n"
    "    if mine:\n"
    "        raise ctx.refuse('already_ordered')\n"
    "    total = _count(conn, sa.select(sa.func.count()).select_from(orders).where(\n"
    "        orders.c.product_id == p['product_id']))\n"
    "    if total >= p['stock']:\n"
    "        raise SoldOut('sold out')\n"
    "    limit = None\n"
    "    for mapping in ctx.settings['limits']:\n"
    "        if mapping['category'] == p['category']:\n"
    "            limit = mapping['orders']\n"
    "    if limit is not None:\n"
    "        n = _count(conn, sa.select(sa.func.count()).select_from(\n"
    "            orders.join(product, orders.c.product_id == product.c.product_id)).where(\n"
    "            orders.c.user_id == u['user_id'], product.c.category == p['category']))\n"
    "        if n >= limit:\n"
    "            raise ctx.refuse('too_many')\n"
    "    today = ctx.today()\n"
    "    conn.execute(orders.insert().values(\n"
    "        user_id=u['user_id'], product_id=p['product_id'], ordered_on=today))\n"
    "    return {'user': u['handle'], 'product': p['slug'], 'ordered_on': today}\n"
    "\n"
    "\n"
    "def restock(ctx):\n"
    "    product = ctx.tables['product']\n"
    "    p = ctx.path['product']\n"
    "    stock = p['stock'] + ctx.body['amount']\n"
    "    ctx.connection.execute(product.update().where(\n"
    "        product.c.product_id == p['product_id']).values(stock=stock))\n"
    "    return {'product': p['slug'], 'stock': stock}\n"
    "\n"
    "\n"
    "def clear_out(ctx):\n"
    "    orders = ctx.tables['orders']\n"
    "    product = ctx.tables['product']\n"
    "    p = ctx.path['product']\n"
    "    ctx.connection.execute(orders.delete().where(orders.c.product_id == p['product_id']))\n"
    "    ctx.connection.execute(product.update().where(\n"
    "        product.c.product_id == p['product_id']).values(stock=0))\n"
    "    return {'product': p['slug'], 'stock': 0}\n"
    "\n"
    "\n"
    "def move_product(ctx):\n"
    "    product = ctx.tables['product']\n"
    "    p = ctx.path['product']\n"
    "    ctx.connection.execute(product.update().where(\n"
    "        product.c.product_id == p['product_id']).values(category=ctx.body['category']))\n"
    "    return None\n"
    "\n"
    "\n"
    "def me(ctx):\n"
    "    if ctx.user is None:\n"
    "        return {'handle': None}\n"
    "    return {'handle': ctx.user['handle']}\n"
)


def _write_project(project, target, pg_dsn=None, pg_schema=None):
    project.mkdir(parents=True, exist_ok=True)
    (project / "models").mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    if target == "duckdb":
        output = (
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(str(project / "dev.duckdb")) + "\n"
            "      schema: main\n"
        )
    else:
        output = (
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + repr(pg_dsn) + "\n"
            "      schema: " + repr(pg_schema) + "\n"
        )
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n" + output
    )
    (project / "models" / "shop.yml").write_text(SHOP_YML)
    (project / "models" / "api.yml").write_text(API_YML)


FIXED_NOW = datetime.datetime(2026, 3, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)


def _clock():
    return FIXED_NOW


def _current_user_dependency():
    from fastapi import Request

    def current_user(request: Request):
        value = request.headers.get("X-User")
        if value is None:
            return None
        return int(value)

    return current_user


SETTINGS = {"limits": [{"category": "book", "orders": 1},
                       {"category": "record", "orders": 2}]}


# ---------------------------------------------------------------------------
# fixture: the app on each target


@pytest.fixture(params=["duckdb", "postgres"])
def app_env(request, tmp_path):
    target = request.param
    pg_dsn = None
    pg_schema = None
    if target == "postgres":
        pg_dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not pg_dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pg_schema = "cs_api_001_" + uuid.uuid4().hex[:10]

    import sqlalchemy as sa

    project = tmp_path / "project"
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    (rules_dir / "shop_rules.py").write_text(SHOP_RULES)
    _write_project(project, target, pg_dsn, pg_schema)

    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    if target == "duckdb":
        database_url = "duckdb:///" + str(project / "dev.duckdb")
    else:
        database_url = _sa_url(pg_dsn)

    _purge_modules()
    sys.path.insert(0, str(rules_dir))
    sys.path.insert(0, str(project))
    app = None
    try:
        # dmt export fastapi --out <dir>/shop_api
        code = export_task.main(
            ["export", "fastapi", "--out", str(project / "shop_api")] + common
        )
        assert code == 0
        assert (project / "shop_api" / "app.py").is_file()

        # dmt apply
        apply_task = _load_apply_task()
        tables_mod = importlib.import_module("shop_api.tables")
        if apply_task is not None:
            code = apply_task.main(["apply"] + common)
            assert code == 0
        else:
            setup_engine = sa.create_engine(database_url)
            try:
                with setup_engine.begin() as conn:
                    if target == "postgres":
                        conn.execute(sa.text('CREATE SCHEMA IF NOT EXISTS "' + pg_schema + '"'))
                    tables_mod.metadata.create_all(conn)
            finally:
                setup_engine.dispose()

        app_mod = importlib.import_module("shop_api.app")
        app = app_mod.create_app(
            database_url,
            current_user=_current_user_dependency(),
            settings=SETTINGS,
            clock=_clock,
        )

        T = tables_mod.TABLES
        engine = app.state.engine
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
                {"product_id": 1, "reading_date": datetime.date(2026, 1, 15), "price": 100},
                {"product_id": 1, "reading_date": datetime.date(2026, 2, 15), "price": 120},
            ])

        yield app
    finally:
        if app is not None:
            try:
                app.state.engine.dispose()
            except Exception:
                pass
        for p in (str(project), str(rules_dir)):
            while p in sys.path:
                sys.path.remove(p)
        _purge_modules()
        if target == "postgres":
            drop_engine = sa.create_engine(_sa_url(pg_dsn))
            try:
                with drop_engine.begin() as conn:
                    conn.execute(sa.text('DROP SCHEMA IF EXISTS "' + pg_schema + '" CASCADE'))
            finally:
                drop_engine.dispose()


# ---------------------------------------------------------------------------
# the criterion


def _is_json_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def test_cs_api_001_public_table_routes(app_env):
    from fastapi.testclient import TestClient

    with TestClient(app_env) as client:
        r_all = client.get("/products")
        r_cat = client.get("/products", params={"category": "record"})
        r_page = client.get("/products?limit=1&offset=1")
        r_get = client.get("/products/atlas")
        r_prices = client.get("/products/atlas/prices")
        r_none = client.get("/products/none")
        r_none_prices = client.get("/products/none/prices")
        r_categories = client.get("/categories")

    # 1: atlas, blue and comet, each with exactly slug, name and category
    assert r_all.status_code == 200, r_all.text
    body = r_all.json()
    assert isinstance(body, list)
    assert [field(row, "slug") for row in body] == ["atlas", "blue", "comet"]
    for row in body:
        assert set(row.keys()) == {"slug", "name", "category"}
    by_slug = {row["slug"]: row for row in body}
    assert by_slug["atlas"] == {"slug": "atlas", "name": "Atlas", "category": "book"}
    assert by_slug["blue"] == {"slug": "blue", "name": "Blue", "category": "record"}
    assert by_slug["comet"] == {"slug": "comet", "name": "Comet", "category": "book"}

    # 2: filtered by category: only blue
    assert r_cat.status_code == 200, r_cat.text
    cat_body = r_cat.json()
    assert isinstance(cat_body, list)
    assert [row["slug"] for row in cat_body] == ["blue"]

    # 3: second page of one: only blue
    assert r_page.status_code == 200, r_page.text
    page_body = r_page.json()
    assert isinstance(page_body, list)
    assert [row["slug"] for row in page_body] == ["blue"]

    # 4: the get is atlas
    assert r_get.status_code == 200, r_get.text
    atlas = r_get.json()
    assert isinstance(atlas, dict)
    assert atlas["slug"] == "atlas"
    assert atlas["name"] == "Atlas"
    assert atlas["category"] == "book"

    # 5: the two readings, newest first, prices as JSON numbers
    assert r_prices.status_code == 200, r_prices.text
    readings = r_prices.json()
    assert isinstance(readings, list)
    assert len(readings) == 2
    assert [row["reading_date"] for row in readings] == ["2026-02-15", "2026-01-15"]
    for row in readings:
        assert _is_json_number(row["price"]), row
    assert [row["price"] for row in readings] == [120, 100]

    # 6, 7: unknown product
    assert r_none.status_code == 404, r_none.text
    assert r_none.json() == {"error": "unknown_product"}
    assert r_none_prices.status_code == 404, r_none_prices.text
    assert r_none_prices.json() == {"error": "unknown_product"}

    # 8: the categories book and record
    assert r_categories.status_code == 200, r_categories.text
    categories = r_categories.json()
    assert isinstance(categories, list)
    assert sorted(row["code"] for row in categories) == ["book", "record"]