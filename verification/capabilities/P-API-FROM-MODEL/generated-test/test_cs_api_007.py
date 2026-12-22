# hotdocs-criterion: sha256:6a02db92f7cf9912aa883cfb0b00c68bdf0ed695f1020ed31793229c57d02773
"""CS-API-007: a bound route whose handler writes and then raises answers
500 {"error": "internal_error"} without the exception's message, and its
write is rolled back, on both a duckdb and a postgres target."""

import importlib
import importlib.util
import json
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


SECRET = "secret-detail-cs-api-007-do-not-leak"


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
    "    primary_key: [user_id]\n"
    "    columns:\n"
    "      - {name: user_id, type: bigint}\n"
    "      - {name: handle, type: string(40), nullable: false, unique: true}\n"
    "      - {name: email, type: string(320), nullable: false, classification: pii}\n"
    "      - {name: is_operator, type: boolean, nullable: false}\n"
    "  - name: category\n"
    "    primary_key: [code]\n"
    "    columns:\n"
    "      - {name: code, type: string(20)}\n"
    "      - {name: name, type: string(100), nullable: false}\n"
    "  - name: product\n"
    "    primary_key: [product_id]\n"
    "    columns:\n"
    "      - {name: product_id, type: bigint}\n"
    "      - {name: slug, type: string(80), nullable: false, unique: true}\n"
    "      - {name: name, type: string(200), nullable: false}\n"
    "      - {name: category, type: string(20), nullable: false, references: \"ref('category')\"}\n"
    "      - {name: stock, type: integer, nullable: false}\n"
    "  - name: price_reading\n"
    "    primary_key: [product_id, reading_date]\n"
    "    columns:\n"
    "      - {name: product_id, type: bigint, nullable: false, references: \"ref('product')\"}\n"
    "      - {name: reading_date, type: date, nullable: false}\n"
    "      - {name: price, type: \"decimal(10,0)\", nullable: false}\n"
    "  - name: orders\n"
    "    primary_key: [user_id, product_id]\n"
    "    columns:\n"
    "      - {name: user_id, type: bigint, nullable: false, references: \"ref('app_user')\"}\n"
    "      - {name: product_id, type: bigint, nullable: false, references: \"ref('product')\"}\n"
    "      - {name: ordered_on, type: date, nullable: false}\n"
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


def shop_rules_source():
    return (
        "import sqlalchemy as sa\n"
        "\n"
        "SECRET = " + repr(SECRET) + "\n"
        "\n"
        "\n"
        "def is_operator(user):\n"
        "    return user['is_operator']\n"
        "\n"
        "\n"
        "def order_product(ctx):\n"
        "    product = ctx.path['product']\n"
        "    orders = ctx.tables['orders']\n"
        "    ctx.connection.execute(orders.insert().values(\n"
        "        user_id=ctx.user['user_id'],\n"
        "        product_id=product['product_id'],\n"
        "        ordered_on=ctx.today(),\n"
        "    ))\n"
        "    raise ValueError(SECRET)\n"
        "\n"
        "\n"
        "def restock(ctx):\n"
        "    product = ctx.path['product']\n"
        "    table = ctx.tables['product']\n"
        "    new_stock = product['stock'] + ctx.body['amount']\n"
        "    ctx.connection.execute(table.update()\n"
        "        .where(table.c.product_id == product['product_id'])\n"
        "        .values(stock=new_stock))\n"
        "    return {'product': product['slug'], 'stock': new_stock}\n"
        "\n"
        "\n"
        "def clear_out(ctx):\n"
        "    product = ctx.path['product']\n"
        "    orders = ctx.tables['orders']\n"
        "    table = ctx.tables['product']\n"
        "    ctx.connection.execute(orders.delete()\n"
        "        .where(orders.c.product_id == product['product_id']))\n"
        "    ctx.connection.execute(table.update()\n"
        "        .where(table.c.product_id == product['product_id'])\n"
        "        .values(stock=0))\n"
        "    return {'product': product['slug'], 'stock': 0}\n"
        "\n"
        "\n"
        "def move_product(ctx):\n"
        "    product = ctx.path['product']\n"
        "    table = ctx.tables['product']\n"
        "    ctx.connection.execute(table.update()\n"
        "        .where(table.c.product_id == product['product_id'])\n"
        "        .values(category=ctx.body['category']))\n"
        "    return None\n"
        "\n"
        "\n"
        "def me(ctx):\n"
        "    if ctx.user is None:\n"
        "        return {'handle': None}\n"
        "    return {'handle': ctx.user['handle']}\n"
    )


def postgres_url(dsn):
    try:
        import psycopg  # noqa: F401
        driver = "psycopg"
        arg = "conninfo"
    except ImportError:
        driver = "psycopg2"
        arg = "dsn"
    if "://" in dsn:
        return "postgresql+" + driver + "://" + dsn.split("://", 1)[1], None
    return "postgresql+" + driver + "://", {"connect_args": {arg: dsn}}


def purge_modules():
    for name in list(sys.modules):
        if name == "shop_api" or name.startswith("shop_api.") or name == "shop_rules":
            del sys.modules[name]


def run_apply(project):
    gen = next(p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / "apply-task"
    if (base / "apply_task.py").is_file():
        path = base / "apply_task.py"
    elif (base / "apply_task" / "__init__.py").is_file():
        path = base / "apply_task" / "__init__.py"
    else:
        return False
    apply_task = load_module(path, "apply_task")
    code = apply_task.main(
        ["apply", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    assert code == 0, "dmt apply exited " + repr(code)
    return True


@pytest.fixture(params=["duckdb", "postgres"])
def shop(request, tmp_path):
    kind = request.param
    pg_dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if kind == "postgres" and not pg_dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")

    project = tmp_path / "project"
    (project / "models").mkdir(parents=True)
    pylib = tmp_path / "pylib"
    pylib.mkdir()

    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    engine_options = None
    schema = None
    if kind == "duckdb":
        db_path = str(project / "dev.duckdb")
        output = (
            "{type: duckdb, path: " + json.dumps(db_path) + ", schema: main}"
        )
        url = "duckdb:///" + db_path
    else:
        schema = "dmt_cs_api_007_" + uuid.uuid4().hex[:12]
        output = (
            "{type: postgres, dsn: " + json.dumps(pg_dsn)
            + ", schema: " + json.dumps(schema) + "}"
        )
        url, engine_options = postgres_url(pg_dsn)
    (project / "profiles.yml").write_text(
        "shop:\n  target: dev\n  outputs:\n    dev: " + output + "\n"
    )
    (project / "models" / "shop.yml").write_text(SHOP_YML)
    (project / "models" / "api.yml").write_text(API_YML)
    (pylib / "shop_rules.py").write_text(shop_rules_source())

    purge_modules()
    sys.path.insert(0, str(pylib))
    sys.path.insert(0, str(project))
    importlib.invalidate_caches()

    app = None
    try:
        code = export_task.main(
            ["export", "fastapi", "--out", str(project / "shop_api"),
             "--project-dir", str(project), "--profiles-dir", str(project)]
        )
        assert code == 0, "dmt export fastapi exited " + repr(code)

        applied = run_apply(project)

        app_module = importlib.import_module("shop_api.app")
        tables_module = importlib.import_module("shop_api.tables")

        from fastapi import Header

        def current_user(x_user: Optional[str] = Header(None, alias="X-User")):
            if x_user is None:
                return None
            try:
                return int(x_user)
            except ValueError:
                return None

        def clock():
            return datetime(2026, 3, 1, 12, 0, 0, tzinfo=timezone.utc)

        kwargs = {
            "current_user": current_user,
            "settings": {"limits": [{"category": "book", "orders": 1},
                                    {"category": "record", "orders": 2}]},
            "clock": clock,
        }
        if engine_options is not None:
            kwargs["engine_options"] = engine_options
        app = app_module.create_app(url, **kwargs)
        engine = field(app.state, "engine")

        import sqlalchemy as sa

        tables = tables_module.TABLES
        if not applied:
            with engine.begin() as conn:
                if schema is not None:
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
                {"product_id": 1, "reading_date": date(2026, 1, 1), "price": 10},
                {"product_id": 1, "reading_date": date(2026, 2, 1), "price": 12},
            ])

        yield {"app": app, "engine": engine, "tables": tables}
    finally:
        if app is not None:
            try:
                field(app.state, "engine").dispose()
            except Exception:
                pass
        if schema is not None:
            import sqlalchemy as sa
            cleanup = sa.create_engine(url, **(engine_options or {}))
            try:
                with cleanup.begin() as conn:
                    conn.execute(sa.text('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE'))
            finally:
                cleanup.dispose()
        for entry in (str(project), str(pylib)):
            while entry in sys.path:
                sys.path.remove(entry)
        purge_modules()


def test_cs_api_007_handler_error_is_500_and_rolls_back(shop):
    import sqlalchemy as sa
    from fastapi.testclient import TestClient

    client = TestClient(shop["app"], raise_server_exceptions=False)
    response = client.post("/products/blue/orders", headers={"X-User": "2"})

    assert response.status_code == 500, response.text
    assert response.json() == {"error": "internal_error"}
    assert SECRET not in response.text
    assert "ValueError" not in response.text

    with shop["engine"].connect() as conn:
        count = conn.execute(
            sa.select(sa.func.count()).select_from(shop["tables"]["orders"])
        ).scalar()
    assert count == 0