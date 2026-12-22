# hotdocs-criterion: sha256:d386843ac4e88b19c76a1c32e88d655efd10a55bab0d28c2047c96a28f8d0a23
"""CS-API-003: bound route order_product answers 401, 201, 409, 409 and 404,
and leaves exactly one row in the orders table, on duckdb and postgres."""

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


FIXED_NOW = datetime(2026, 3, 14, 12, 0, 0, tzinfo=timezone.utc)
FIXED_DATE = "2026-03-14"

SETTINGS = {"limits": [{"category": "book", "orders": 1},
                       {"category": "record", "orders": 2}]}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


SHOP_YML = """version: 1
entities:
  - name: app_user
    primary_key: [user_id]
    columns:
      - name: user_id
        type: bigint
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
      - name: name
        type: string(100)
        nullable: false
  - name: product
    primary_key: [product_id]
    columns:
      - name: product_id
        type: bigint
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

SHOP_RULES = '''import sqlalchemy as sa


class SoldOut(Exception):
    code = "sold_out"

    def __init__(self):
        super().__init__("sold_out")
        self.code = "sold_out"


def is_operator(user):
    return user["is_operator"]


def order_product(ctx):
    orders = ctx.tables["orders"]
    product = ctx.tables["product"]
    row = ctx.path["product"]
    user = ctx.user
    conn = ctx.connection
    count = conn.execute(
        sa.select(sa.func.count()).select_from(orders)
        .where(orders.c.product_id == row["product_id"])
    ).scalar_one()
    mine = conn.execute(
        sa.select(sa.func.count()).select_from(orders)
        .where(orders.c.product_id == row["product_id"])
        .where(orders.c.user_id == user["user_id"])
    ).scalar_one()
    if mine:
        raise ctx.refuse("already_ordered")
    if count >= row["stock"]:
        raise SoldOut()
    limit = None
    for item in ctx.settings["limits"]:
        if item["category"] == row["category"]:
            limit = item["orders"]
    if limit is not None:
        same = conn.execute(
            sa.select(sa.func.count())
            .select_from(orders.join(product, orders.c.product_id == product.c.product_id))
            .where(orders.c.user_id == user["user_id"])
            .where(product.c.category == row["category"])
        ).scalar_one()
        if same >= limit:
            raise ctx.refuse("too_many")
    today = ctx.today()
    conn.execute(orders.insert().values(
        user_id=user["user_id"], product_id=row["product_id"], ordered_on=today))
    return {"user": user["handle"], "product": row["slug"], "ordered_on": today}


def _stock(ctx, row):
    product = ctx.tables["product"]
    stock = ctx.connection.execute(
        sa.select(product.c.stock).where(product.c.product_id == row["product_id"])
    ).scalar_one()
    return {"product": row["slug"], "stock": stock}


def restock(ctx):
    product = ctx.tables["product"]
    row = ctx.path["product"]
    ctx.connection.execute(
        product.update().where(product.c.product_id == row["product_id"])
        .values(stock=product.c.stock + ctx.body["amount"]))
    return _stock(ctx, row)


def clear_out(ctx):
    product = ctx.tables["product"]
    orders = ctx.tables["orders"]
    row = ctx.path["product"]
    ctx.connection.execute(orders.delete().where(orders.c.product_id == row["product_id"]))
    ctx.connection.execute(
        product.update().where(product.c.product_id == row["product_id"]).values(stock=0))
    return _stock(ctx, row)


def move_product(ctx):
    product = ctx.tables["product"]
    row = ctx.path["product"]
    ctx.connection.execute(
        product.update().where(product.c.product_id == row["product_id"])
        .values(category=ctx.body["category"]))
    return None


def me(ctx):
    if ctx.user is None:
        return {"handle": None}
    return {"handle": ctx.user["handle"]}
'''


def current_user_dependency():
    from fastapi import Header

    def current_user(x_user: Optional[str] = Header(default=None)):
        if x_user is None:
            return None
        try:
            return int(x_user)
        except ValueError:
            return None

    return current_user


def fixed_clock():
    return FIXED_NOW


def gen_dir():
    return next(p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen")


def run_apply(project_dir):
    """Run `dmt apply` through the component owning the verb, if present.

    Returns its exit code, or None when no apply component is found."""
    gen = gen_dir()
    for slug in ("apply-task", "deploy-task"):
        name = slug.replace("-", "_")
        base = gen / slug
        flat = base / (name + ".py")
        pkg = base / name / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        module = load_module(str(path), name)
        return module.main(["apply", "--project-dir", str(project_dir),
                            "--profiles-dir", str(project_dir)])
    return None


def purge_modules():
    for key in list(sys.modules):
        if key == "shop_api" or key.startswith("shop_api.") or key == "shop_rules":
            del sys.modules[key]


def write_project(project_dir, target_kind, dsn, schema):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "models").mkdir()
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    if target_kind == "duckdb":
        output = ("    dev:\n"
                  "      type: duckdb\n"
                  "      path: " + repr(str(project_dir / "dev.duckdb")) + "\n"
                  "      schema: main\n")
    else:
        output = ("    dev:\n"
                  "      type: postgres\n"
                  "      dsn: " + repr(dsn) + "\n"
                  "      schema: " + repr(schema) + "\n")
    (project_dir / "profiles.yml").write_text(
        "shop:\n  target: dev\n  outputs:\n" + output)
    (project_dir / "models" / "shop.yml").write_text(SHOP_YML)
    (project_dir / "models" / "api.yml").write_text(API_YML)


def seed(engine, tables_module):
    tables = tables_module.TABLES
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
            {"product_id": 1, "reading_date": date(2026, 3, 1), "price": 100},
            {"product_id": 1, "reading_date": date(2026, 3, 10), "price": 120},
        ])


def error_code(response):
    body = response.json()
    return field(body, "error")


@pytest.mark.parametrize("target_kind", ["duckdb", "postgres"])
def test_cs_api_003_order_product_answers(tmp_path, target_kind):
    import sqlalchemy as sa
    from fastapi.testclient import TestClient

    dsn = None
    schema = None
    if target_kind == "postgres":
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        schema = "cs_api_003_" + uuid.uuid4().hex[:10]

    project_dir = tmp_path / "project"
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    (rules_dir / "shop_rules.py").write_text(SHOP_RULES)
    write_project(project_dir, target_kind, dsn, schema)

    if target_kind == "duckdb":
        url = "duckdb:///" + str(project_dir / "dev.duckdb")
    else:
        url = dsn
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]

    added_paths = [str(rules_dir), str(project_dir)]
    for p in added_paths:
        sys.path.insert(0, p)
    purge_modules()
    app = None
    try:
        rc = run_apply(project_dir)
        if rc is not None:
            assert rc == 0, "dmt apply failed"

        rc = export_task.main(["export", "fastapi", "--out", "shop_api",
                               "--project-dir", str(project_dir),
                               "--profiles-dir", str(project_dir)])
        assert rc == 0, "dmt export fastapi failed"
        assert (project_dir / "shop_api" / "app.py").is_file()

        importlib.invalidate_caches()
        tables_module = importlib.import_module("shop_api.tables")
        app_module = importlib.import_module("shop_api.app")

        setup_engine = sa.create_engine(url)
        try:
            if rc is not None and run_apply is None:
                pass
            if not _tables_exist(setup_engine, tables_module):
                if target_kind == "postgres":
                    with setup_engine.begin() as conn:
                        conn.execute(sa.text('CREATE SCHEMA IF NOT EXISTS "' + schema + '"'))
                tables_module.metadata.create_all(setup_engine)
            seed(setup_engine, tables_module)
        finally:
            setup_engine.dispose()

        app = app_module.create_app(
            url,
            current_user=current_user_dependency(),
            settings=SETTINGS,
            clock=fixed_clock,
        )

        with TestClient(app) as client:
            anonymous = client.post("/products/atlas/orders")
            first = client.post("/products/atlas/orders", headers={"X-User": "2"})
            again = client.post("/products/atlas/orders", headers={"X-User": "2"})
            operator = client.post("/products/atlas/orders", headers={"X-User": "1"})
            unknown = client.post("/products/none/orders", headers={"X-User": "2"})

        assert anonymous.status_code == 401, anonymous.text
        assert error_code(anonymous) == "not_signed_in"

        assert first.status_code == 201, first.text
        assert first.json() == {"user": "bo", "product": "atlas", "ordered_on": FIXED_DATE}

        assert again.status_code == 409, again.text
        assert error_code(again) == "already_ordered"

        assert operator.status_code == 409, operator.text
        assert error_code(operator) == "sold_out"

        assert unknown.status_code == 404, unknown.text
        assert error_code(unknown) == "unknown_product"

        app.state.engine.dispose()
        check_engine = sa.create_engine(url)
        try:
            with check_engine.connect() as conn:
                count = conn.execute(
                    sa.select(sa.func.count()).select_from(tables_module.TABLES["orders"])
                ).scalar_one()
        finally:
            check_engine.dispose()
        assert count == 1
    finally:
        if app is not None:
            try:
                app.state.engine.dispose()
            except Exception:
                pass
        if target_kind == "postgres":
            drop_engine = sa.create_engine(url)
            try:
                with drop_engine.begin() as conn:
                    conn.execute(sa.text('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE'))
            finally:
                drop_engine.dispose()
        purge_modules()
        for p in added_paths:
            if p in sys.path:
                sys.path.remove(p)


def _tables_exist(engine, tables_module):
    import sqlalchemy as sa

    table = tables_module.TABLES["orders"]
    inspector = sa.inspect(engine)
    try:
        return inspector.has_table(table.name, schema=table.schema)
    except Exception:
        return False