# hotdocs-criterion: sha256:1faad830946965b066d768cbf917e06cdf2f3f73114614edd41cc0ed2db00eb1
"""CS-API-013: GET /me answers for no user, a known user and a user without a row,
and a user without a row cannot place an order."""

import importlib
import importlib.util
import os
import sys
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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
    "def _limit(ctx, category):\n"
    "    for mapping in ctx.settings['limits']:\n"
    "        if mapping['category'] == category:\n"
    "            return mapping['orders']\n"
    "    return None\n"
    "\n"
    "\n"
    "def order_product(ctx):\n"
    "    orders = ctx.tables['orders']\n"
    "    product_t = ctx.tables['product']\n"
    "    product = ctx.path['product']\n"
    "    user = ctx.user\n"
    "    conn = ctx.connection\n"
    "    rows = conn.execute(sa.select(orders.c.user_id).where(\n"
    "        orders.c.product_id == product['product_id'])).all()\n"
    "    if any(r[0] == user['user_id'] for r in rows):\n"
    "        raise ctx.refuse('already_ordered')\n"
    "    if len(rows) >= product['stock']:\n"
    "        raise SoldOut('sold out')\n"
    "    limit = _limit(ctx, product['category'])\n"
    "    if limit is not None:\n"
    "        count = conn.execute(\n"
    "            sa.select(sa.func.count())\n"
    "            .select_from(orders.join(product_t, orders.c.product_id == product_t.c.product_id))\n"
    "            .where(orders.c.user_id == user['user_id'])\n"
    "            .where(product_t.c.category == product['category'])\n"
    "        ).scalar_one()\n"
    "        if count >= limit:\n"
    "            raise ctx.refuse('too_many')\n"
    "    today = ctx.today()\n"
    "    conn.execute(orders.insert().values(user_id=user['user_id'],\n"
    "        product_id=product['product_id'], ordered_on=today))\n"
    "    return {'user': user['handle'], 'product': product['slug'], 'ordered_on': today}\n"
    "\n"
    "\n"
    "def restock(ctx):\n"
    "    product_t = ctx.tables['product']\n"
    "    product = ctx.path['product']\n"
    "    stock = product['stock'] + ctx.body['amount']\n"
    "    ctx.connection.execute(product_t.update().where(\n"
    "        product_t.c.product_id == product['product_id']).values(stock=stock))\n"
    "    return {'product': product['slug'], 'stock': stock}\n"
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
    "        product_t.c.product_id == product['product_id']).values(category=ctx.body['category']))\n"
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


def _sqlalchemy_postgres_url(dsn):
    url = dsn
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        try:
            import psycopg  # noqa: F401
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        except ImportError:
            pass
    return url


def _gen_dir():
    for parent in Path(api_compiler.__file__).resolve().parents:
        if parent.name == "gen":
            return parent
    return None


def _run_apply(project):
    """Run `dmt apply` through the component that owns the verb, when one is found."""
    gen = _gen_dir()
    if gen is None:
        return False
    for slug in ("apply-task", "dmt-cli"):
        module_name = slug.replace("-", "_")
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        if module_name in sys.modules and getattr(sys.modules[module_name], "__file__", None) \
                and Path(sys.modules[module_name].__file__).resolve() == path.resolve():
            module = sys.modules[module_name]
        else:
            module = load_module(str(path), module_name)
        code = module.main(["apply", "--project-dir", str(project), "--profiles-dir", str(project)])
        assert code == 0, "dmt apply exited " + repr(code)
        return True
    return False


def _current_user_dependency():
    from fastapi import Request

    def current_user(request: Request):
        value = request.headers.get("X-User")
        if value is None or value == "":
            return None
        return int(value)

    return current_user


def _clock():
    return datetime(2026, 3, 14, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture(params=["duckdb", "postgres"])
def app_env(request, tmp_path):
    import sqlalchemy as sa

    target = request.param
    project = tmp_path / "project"
    project.mkdir()
    (project / "models").mkdir()
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    schema = "main"
    if target == "duckdb":
        db_path = str(project / "dev.duckdb")
        output = (
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(db_path) + "\n"
            "      schema: main\n"
        )
        url = "duckdb:///" + db_path
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is unset")
        schema = "cs_api_013_" + uuid.uuid4().hex[:12]
        output = (
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + repr(dsn) + "\n"
            "      schema: " + repr(schema) + "\n"
        )
        url = _sqlalchemy_postgres_url(dsn)

    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n" + output
    )
    (project / "models" / "shop.yml").write_text(SHOP_YML)
    (project / "models" / "api.yml").write_text(API_YML)
    (rules_dir / "shop_rules.py").write_text(SHOP_RULES)

    _purge_modules()
    sys.path.insert(0, str(rules_dir))
    sys.path.insert(0, str(project))
    app = None
    try:
        applied = _run_apply(project)

        code = export_task.main([
            "export", "fastapi", "--out", str(project / "shop_api"),
            "--project-dir", str(project), "--profiles-dir", str(project),
        ])
        assert code == 0, "dmt export fastapi exited " + repr(code)

        importlib.invalidate_caches()
        app_module = importlib.import_module("shop_api.app")
        tables_module = importlib.import_module("shop_api.tables")

        app = app_module.create_app(
            url,
            current_user=_current_user_dependency(),
            settings={"limits": [{"category": "book", "orders": 1},
                                 {"category": "record", "orders": 2}]},
            clock=_clock,
        )
        engine = app.state.engine
        tables = tables_module.TABLES

        if not applied:
            with engine.begin() as conn:
                if target == "postgres":
                    conn.execute(sa.text('CREATE SCHEMA IF NOT EXISTS "' + schema + '"'))
                tables_module.metadata.create_all(conn)

        with engine.begin() as conn:
            conn.execute(tables["app_user"].insert(), [
                {"user_id": 1, "handle": "ada", "email": "ada@example.com", "is_operator": True},
                {"user_id": 2, "handle": "bo", "email": "bo@example.com", "is_operator": False},
            ])
            conn.execute(tables["category"].insert(), [
                {"code": "book", "name": "Books"},
                {"code": "record", "name": "Records"},
            ])
            conn.execute(tables["product"].insert(), [
                {"product_id": 1, "slug": "atlas", "name": "Atlas", "category": "book", "stock": 1},
                {"product_id": 2, "slug": "blue", "name": "Blue", "category": "record", "stock": 5},
                {"product_id": 3, "slug": "comet", "name": "Comet", "category": "book", "stock": 5},
            ])
            conn.execute(tables["price_reading"].insert(), [
                {"product_id": 1, "reading_date": date(2026, 3, 1), "price": 10},
                {"product_id": 1, "reading_date": date(2026, 3, 8), "price": 12},
            ])

        yield {"app": app, "tables": tables, "engine": engine}
    finally:
        if app is not None:
            try:
                app.state.engine.dispose()
            except Exception:
                pass
        if target == "postgres":
            drop_engine = sa.create_engine(url)
            try:
                with drop_engine.begin() as conn:
                    conn.execute(sa.text('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE'))
            finally:
                drop_engine.dispose()
        for p in (str(project), str(rules_dir)):
            while p in sys.path:
                sys.path.remove(p)
        _purge_modules()


def test_cs_api_013_me_and_user_without_row(app_env):
    import sqlalchemy as sa
    from fastapi.testclient import TestClient

    client = TestClient(app_env["app"])

    anonymous = client.get("/me")
    assert anonymous.status_code == 200, anonymous.text
    assert anonymous.json() == {"handle": None}

    bo = client.get("/me", headers={"X-User": "2"})
    assert bo.status_code == 200, bo.text
    assert bo.json() == {"handle": "bo"}

    ghost = client.get("/me", headers={"X-User": "99"})
    assert ghost.status_code == 200, ghost.text
    assert ghost.json() == {"handle": None}

    order = client.post("/products/blue/orders", headers={"X-User": "99"})
    assert order.status_code == 401, order.text
    body = order.json()
    assert field(body, "error") == "not_signed_in"

    orders = app_env["tables"]["orders"]
    with app_env["engine"].connect() as conn:
        count = conn.execute(sa.select(sa.func.count()).select_from(orders)).scalar_one()
    assert count == 0