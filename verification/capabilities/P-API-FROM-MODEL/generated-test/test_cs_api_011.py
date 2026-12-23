# hotdocs-criterion: sha256:1e7a1251f666bd9c0380b6ad13dec0155a955295225a472c8c3745b47a994da0
"""CS-API-011: a bound route's writes are rolled back when its handler raises.

Given, for each of a duckdb target and a postgres target, the app, and an
  order of blue by user 2
When POST /products/blue/clear-out is sent as user 1, with a clear_out
  that raises ValueError after its two writes, and then with the usual one
Then the first answer is 500 and blue still has its order and stock 5,
  and the second is 200 with stock 0 and blue has no orders
"""

import datetime
import importlib
import importlib.util
import os
import sys
import typing
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi import Header
from fastapi.testclient import TestClient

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


PROJECT_YML = "name: shop\nconfig-version: 1\n"

SHOP_YML = """version: 1
entities:
  - name: app_user
    primary_key: [user_id]
    columns:
      - name: user_id
        type: bigint
        nullable: false
      - name: handle
        type: string(40)
        nullable: false
        unique: true
      - name: email
        type: string(320)
        nullable: false
        classification: pii
      - name: is_operator
        type: boolean
        nullable: false
  - name: category
    primary_key: [code]
    columns:
      - name: code
        type: string(20)
        nullable: false
      - name: name
        type: string(100)
        nullable: false
  - name: product
    primary_key: [product_id]
    columns:
      - name: product_id
        type: bigint
        nullable: false
      - name: slug
        type: string(80)
        nullable: false
        unique: true
      - name: name
        type: string(200)
        nullable: false
      - name: category
        type: string(20)
        nullable: false
        references: "ref('category')"
      - name: stock
        type: integer
        nullable: false
  - name: price_reading
    primary_key: [product_id, reading_date]
    columns:
      - name: product_id
        type: bigint
        nullable: false
        references: "ref('product')"
      - name: reading_date
        type: date
        nullable: false
      - name: price
        type: decimal(10,0)
        nullable: false
  - name: orders
    primary_key: [user_id, product_id]
    columns:
      - name: user_id
        type: bigint
        nullable: false
        references: "ref('app_user')"
      - name: product_id
        type: bigint
        nullable: false
        references: "ref('product')"
      - name: ordered_on
        type: date
        nullable: false
"""

API_YML = """version: 1
api:
  current_user: {entity: "ref('app_user')"}
  not_found: {app_user: unknown_user}
  resources:
    - entity: ref('product')
      path: /products
      key: slug
      columns: [slug, name, category]
      access: public
      operations: {list: {filters: [category], sort: [slug]}, get: {}}
    - entity: ref('category')
      path: /categories
      access: public
      operations: {list: {}}
    - entity: ref('price_reading')
      path: "/products/{product.slug}/prices"
      columns: [price, reading_date]
      access: public
      operations: {list: {sort: [-reading_date]}}
    - entity: ref('app_user')
      path: /users
      key: handle
      access: public
      operations: {get: {}}
  routes:
    - name: order_product
      method: post
      path: "/products/{product.slug}/orders"
      handler: "shop_rules:order_product"
      lock: ref('orders')
      response: Order
      status: 201
      refusals: {sold_out: 409, already_ordered: 409, too_many: 409}
    - name: clear_out
      method: post
      path: "/products/{product.slug}/clear-out"
      handler: "shop_rules:clear_out"
      guard: "shop_rules:is_operator"
      lock: ref('orders')
      response: Stock
    - name: move_product
      method: post
      path: "/products/{product.slug}/category"
      handler: "shop_rules:move_product"
      guard: "shop_rules:is_operator"
      body: Move
    - name: me
      method: get
      path: /me
      handler: "shop_rules:me"
      access: public
      response: Me
    - name: restock
      method: post
      path: "/products/{product.slug}/stock"
      handler: "shop_rules:restock"
      guard: "shop_rules:is_operator"
      body: Restock
      response: Stock
  shapes:
    Order: {user: string, product: string, ordered_on: date}
    Restock: {amount: {type: integer, min: 1, max: 100}}
    Stock: {product: string, stock: integer}
    Move: {category: string(20)}
    Me: {handle: {type: string, nullable: true}}
"""

RULES_HEAD = """import os

import sqlalchemy as sa


class SoldOut(Exception):
    code = "sold_out"


def is_operator(user):
    return user["is_operator"]


def order_product(ctx):
    product = ctx.path["product"]
    orders = ctx.tables["orders"]
    products = ctx.tables["product"]
    conn = ctx.connection
    user = ctx.user
    rows = conn.execute(
        sa.select(orders.c.user_id).where(orders.c.product_id == product["product_id"])
    ).all()
    if any(row[0] == user["user_id"] for row in rows):
        raise ctx.refuse("already_ordered")
    if len(rows) >= product["stock"]:
        raise SoldOut("sold out")
    count = conn.execute(
        sa.select(sa.func.count())
        .select_from(orders.join(products, orders.c.product_id == products.c.product_id))
        .where(orders.c.user_id == user["user_id"])
        .where(products.c.category == product["category"])
    ).scalar_one()
    limit = None
    for mapping in ctx.settings["limits"]:
        if mapping["category"] == product["category"]:
            limit = mapping["orders"]
    if limit is not None and count >= limit:
        raise ctx.refuse("too_many")
    today = ctx.today()
    conn.execute(
        sa.insert(orders).values(
            user_id=user["user_id"], product_id=product["product_id"], ordered_on=today
        )
    )
    return {"user": user["handle"], "product": product["slug"], "ordered_on": today}


def restock(ctx):
    product = ctx.path["product"]
    products = ctx.tables["product"]
    stock = product["stock"] + ctx.body["amount"]
    ctx.connection.execute(
        sa.update(products)
        .where(products.c.product_id == product["product_id"])
        .values(stock=stock)
    )
    return {"product": product["slug"], "stock": stock}


def move_product(ctx):
    product = ctx.path["product"]
    products = ctx.tables["product"]
    ctx.connection.execute(
        sa.update(products)
        .where(products.c.product_id == product["product_id"])
        .values(category=ctx.body["category"])
    )
    return None


def me(ctx):
    if ctx.user is None:
        return {"handle": None}
    return {"handle": ctx.user["handle"]}


"""

RULES_CLEAR_OUT = """

def clear_out(ctx):
    product = ctx.path["product"]
    orders = ctx.tables["orders"]
    products = ctx.tables["product"]
    conn = ctx.connection
    conn.execute(sa.delete(orders).where(orders.c.product_id == product["product_id"]))
    conn.execute(
        sa.update(products)
        .where(products.c.product_id == product["product_id"])
        .values(stock=0)
    )
    if os.path.exists(FAIL_FLAG):
        with open(FAIL_FLAG) as handle:
            if handle.read().strip() == "fail":
                raise ValueError("clear_out failed on purpose")
    return {"product": product["slug"], "stock": 0}
"""


def current_user(x_user: typing.Optional[str] = Header(default=None)):
    if x_user is None or x_user == "":
        return None
    return int(x_user)


def fixed_clock():
    return datetime.datetime(2026, 3, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)


SETTINGS = {"limits": [{"category": "book", "orders": 1}, {"category": "record", "orders": 2}]}


def _pg_driver():
    if importlib.util.find_spec("psycopg2") is not None:
        return "psycopg2"
    if importlib.util.find_spec("psycopg") is not None:
        return "psycopg"
    return None


def _pg_engine_args(dsn):
    """Return (url, engine_options) for the postgres DSN."""
    driver = _pg_driver()
    if "://" in dsn:
        scheme, rest = dsn.split("://", 1)
        if "+" in scheme:
            return dsn, None
        if driver is None:
            return "postgresql://" + rest, None
        return "postgresql+" + driver + "://" + rest, None
    if driver is None:
        pytest.skip("no postgres driver installed")
    key = "dsn" if driver == "psycopg2" else "conninfo"
    return "postgresql+" + driver + "://", {"connect_args": {key: dsn}}


def _purge_modules():
    for name in list(sys.modules):
        if name == "shop_api" or name.startswith("shop_api.") or name == "shop_rules":
            del sys.modules[name]


def _gen_dir():
    return next(p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen")


def _run_apply(project_dir):
    """Run `dmt apply` through the realizing component, when it is present."""
    try:
        gen = _gen_dir()
    except StopIteration:
        return False
    base = gen / "apply-task"
    flat = base / "apply_task.py"
    package = base / "apply_task" / "__init__.py"
    if flat.is_file():
        path = flat
    elif package.is_file():
        path = package
    else:
        return False
    module = load_module(str(path), "apply_task")
    code = module.main(
        ["apply", "--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]
    )
    return code == 0


def _seed(engine, tables):
    with engine.begin() as conn:
        conn.execute(
            tables["app_user"].insert(),
            [
                {"user_id": 1, "handle": "ada", "email": "ada@example.com", "is_operator": True},
                {"user_id": 2, "handle": "bo", "email": "bo@example.com", "is_operator": False},
            ],
        )
        conn.execute(
            tables["category"].insert(),
            [{"code": "book", "name": "Books"}, {"code": "record", "name": "Records"}],
        )
        conn.execute(
            tables["product"].insert(),
            [
                {"product_id": 1, "slug": "atlas", "name": "Atlas", "category": "book", "stock": 1},
                {"product_id": 2, "slug": "blue", "name": "Blue", "category": "record", "stock": 5},
                {"product_id": 3, "slug": "comet", "name": "Comet", "category": "book", "stock": 5},
            ],
        )
        conn.execute(
            tables["price_reading"].insert(),
            [
                {"product_id": 1, "reading_date": datetime.date(2026, 1, 1), "price": 10},
                {"product_id": 1, "reading_date": datetime.date(2026, 2, 1), "price": 12},
            ],
        )
        conn.execute(
            tables["orders"].insert(),
            [{"user_id": 2, "product_id": 2, "ordered_on": datetime.date(2026, 2, 15)}],
        )


def _blue_state(engine, tables):
    product = tables["product"]
    orders = tables["orders"]
    with engine.connect() as conn:
        stock = conn.execute(
            sa.select(product.c.stock).where(product.c.slug == "blue")
        ).scalar_one()
        count = conn.execute(
            sa.select(sa.func.count())
            .select_from(orders)
            .where(orders.c.product_id == 2)
        ).scalar_one()
    return stock, count


@pytest.mark.parametrize("target", ["duckdb", "postgres"])
def test_cs_api_011_clear_out_rolls_back_on_error(target, tmp_path):
    dsn = None
    schema = None
    engine_options = None
    if target == "postgres":
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        schema = "dmt_cs_api_011_" + uuid.uuid4().hex[:12]

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    flag_path = tmp_path / "clear_out_mode.txt"

    (project_dir / "dmt_project.yml").write_text(PROJECT_YML)
    (project_dir / "models").mkdir()
    (project_dir / "models" / "shop.yml").write_text(SHOP_YML)
    (project_dir / "models" / "api.yml").write_text(API_YML)

    if target == "duckdb":
        db_path = str(project_dir / "dev.duckdb")
        profiles = (
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(db_path) + "\n"
            "      schema: main\n"
        )
        database_url = "duckdb:///" + db_path
    else:
        profiles = (
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + repr(dsn) + "\n"
            "      schema: " + repr(schema) + "\n"
        )
        database_url, engine_options = _pg_engine_args(dsn)
    (project_dir / "profiles.yml").write_text(profiles)

    (rules_dir / "shop_rules.py").write_text(
        RULES_HEAD + "FAIL_FLAG = " + repr(str(flag_path)) + "\n" + RULES_CLEAR_OUT
    )

    admin_engine = None
    app = None
    saved_path = list(sys.path)
    _purge_modules()
    try:
        if target == "postgres":
            admin_engine = sa.create_engine(database_url, **(engine_options or {}))
            with admin_engine.begin() as conn:
                conn.execute(sa.text('CREATE SCHEMA "' + schema + '"'))

        out_dir = project_dir / "shop_api"
        code = export_task.main(
            [
                "export",
                "fastapi",
                "--out",
                str(out_dir),
                "--project-dir",
                str(project_dir),
                "--profiles-dir",
                str(project_dir),
            ]
        )
        assert code == 0
        assert (out_dir / "app.py").is_file()

        applied = _run_apply(project_dir)

        sys.path.insert(0, str(rules_dir))
        sys.path.insert(0, str(project_dir))
        importlib.invalidate_caches()

        tables_module = importlib.import_module("shop_api.tables")
        tables = tables_module.TABLES
        app_module = importlib.import_module("shop_api.app")

        kwargs = {
            "current_user": current_user,
            "settings": SETTINGS,
            "clock": fixed_clock,
        }
        if engine_options is not None:
            kwargs["engine_options"] = engine_options
        app = app_module.create_app(database_url, **kwargs)
        engine = app.state.engine

        if not applied:
            tables_module.metadata.create_all(engine, checkfirst=True)

        _seed(engine, tables)
        assert _blue_state(engine, tables) == (5, 1)

        with TestClient(app, raise_server_exceptions=False) as client:
            flag_path.write_text("fail")
            first = client.post("/products/blue/clear-out", headers={"X-User": "1"})
            assert first.status_code == 500
            assert _blue_state(engine, tables) == (5, 1)

            flag_path.write_text("usual")
            second = client.post("/products/blue/clear-out", headers={"X-User": "1"})
            assert second.status_code == 200
            body = second.json()
            assert field(body, "stock") == 0
            assert field(body, "product") == "blue"
            assert _blue_state(engine, tables) == (0, 0)
    finally:
        if app is not None:
            try:
                app.state.engine.dispose()
            except Exception:
                pass
        if admin_engine is not None:
            try:
                with admin_engine.begin() as conn:
                    conn.execute(sa.text('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE'))
            finally:
                admin_engine.dispose()
        sys.path[:] = saved_path
        _purge_modules()