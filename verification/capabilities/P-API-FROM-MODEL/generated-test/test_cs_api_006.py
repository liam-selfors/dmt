# hotdocs-criterion: sha256:22c6b26f020a2b5f84e3ff8c429aa589eeb5d4e5cf1b76c0f4ff3b4e1dc618e1
"""CS-API-006: a held lock on orders makes a bound route answer 503 busy
within the app's lock_timeout, while reads still answer, and the same
order succeeds once the lock is released."""

import concurrent.futures
import datetime
import importlib
import json
import os
import sys
import time
import uuid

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


SHOP_YML = """version: 1
entities:
  - name: app_user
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
    primary_key: [user_id]
  - name: category
    columns:
      - name: code
        type: string(20)
      - name: name
        type: string(100)
        nullable: false
    primary_key: [code]
  - name: product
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
    primary_key: [product_id]
  - name: price_reading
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
    primary_key: [product_id, reading_date]
  - name: orders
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
    primary_key: [user_id, product_id]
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
    product_t = ctx.tables["product"]
    product = ctx.path["product"]
    user = ctx.user
    conn = ctx.connection
    mine = conn.execute(
        sa.select(sa.func.count()).select_from(orders).where(
            orders.c.user_id == user["user_id"],
            orders.c.product_id == product["product_id"],
        )
    ).scalar_one()
    if mine:
        raise ctx.refuse("already_ordered")
    count = conn.execute(
        sa.select(sa.func.count()).select_from(orders).where(
            orders.c.product_id == product["product_id"]
        )
    ).scalar_one()
    if count >= product["stock"]:
        raise SoldOut()
    limit = None
    for mapping in ctx.settings["limits"]:
        if mapping["category"] == product["category"]:
            limit = mapping["orders"]
    if limit is not None:
        in_category = conn.execute(
            sa.select(sa.func.count())
            .select_from(orders.join(product_t, orders.c.product_id == product_t.c.product_id))
            .where(
                orders.c.user_id == user["user_id"],
                product_t.c.category == product["category"],
            )
        ).scalar_one()
        if in_category >= limit:
            raise ctx.refuse("too_many")
    today = ctx.today()
    conn.execute(
        orders.insert().values(
            user_id=user["user_id"],
            product_id=product["product_id"],
            ordered_on=today,
        )
    )
    return {"user": user["handle"], "product": product["slug"], "ordered_on": today}


def _stock(ctx, product):
    product_t = ctx.tables["product"]
    stock = ctx.connection.execute(
        sa.select(product_t.c.stock).where(product_t.c.product_id == product["product_id"])
    ).scalar_one()
    return {"product": product["slug"], "stock": stock}


def restock(ctx):
    product_t = ctx.tables["product"]
    product = ctx.path["product"]
    ctx.connection.execute(
        product_t.update()
        .where(product_t.c.product_id == product["product_id"])
        .values(stock=product_t.c.stock + ctx.body["amount"])
    )
    return _stock(ctx, product)


def clear_out(ctx):
    orders = ctx.tables["orders"]
    product_t = ctx.tables["product"]
    product = ctx.path["product"]
    ctx.connection.execute(
        orders.delete().where(orders.c.product_id == product["product_id"])
    )
    ctx.connection.execute(
        product_t.update()
        .where(product_t.c.product_id == product["product_id"])
        .values(stock=0)
    )
    return _stock(ctx, product)


def move_product(ctx):
    product_t = ctx.tables["product"]
    product = ctx.path["product"]
    ctx.connection.execute(
        product_t.update()
        .where(product_t.c.product_id == product["product_id"])
        .values(category=ctx.body["category"])
    )
    return None


def me(ctx):
    if ctx.user is None:
        return {"handle": None}
    return {"handle": ctx.user["handle"]}
'''


def sqlalchemy_url(dsn):
    url = dsn
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        rest = url[len("postgresql://"):]
        try:
            import psycopg  # noqa: F401
            return "postgresql+psycopg://" + rest
        except ImportError:
            pass
        try:
            import psycopg2  # noqa: F401
            return "postgresql+psycopg2://" + rest
        except ImportError:
            pass
    return url


def fixed_clock():
    return datetime.datetime(2026, 3, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)


def _drop_modules(prefix):
    for name in list(sys.modules):
        if name == prefix or name.startswith(prefix + "."):
            del sys.modules[name]


def _quoted(name):
    return '"' + name.replace('"', '""') + '"'


@pytest.fixture
def postgres_project(tmp_path):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    sqlalchemy = pytest.importorskip("sqlalchemy")

    schema = "cs_api_006_" + uuid.uuid4().hex[:12]
    project = tmp_path / "project"
    (project / "models").mkdir(parents=True)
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
    (project / "models" / "shop.yml").write_text(SHOP_YML)
    (project / "models" / "api.yml").write_text(API_YML)

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    (rules_dir / "shop_rules.py").write_text(SHOP_RULES)

    url = sqlalchemy_url(dsn)
    admin = sqlalchemy.create_engine(url)
    with admin.begin() as conn:
        conn.execute(sqlalchemy.text("CREATE SCHEMA " + _quoted(schema)))

    added_paths = [str(rules_dir), str(project)]
    for p in added_paths:
        sys.path.insert(0, p)
    _drop_modules("shop_rules")
    _drop_modules("shop_api")
    try:
        yield {"project": project, "schema": schema, "url": url, "admin": admin}
    finally:
        for p in added_paths:
            if p in sys.path:
                sys.path.remove(p)
        _drop_modules("shop_rules")
        _drop_modules("shop_api")
        with admin.begin() as conn:
            conn.execute(sqlalchemy.text("DROP SCHEMA IF EXISTS " + _quoted(schema) + " CASCADE"))
        admin.dispose()


def _build_app(ctx):
    import sqlalchemy
    from fastapi import Header
    from typing import Optional

    project = ctx["project"]
    rc = export_task.main(
        [
            "export", "fastapi", "--out", "shop_api",
            "--project-dir", str(project),
            "--profiles-dir", str(project),
        ]
    )
    assert rc == 0
    assert (project / "shop_api" / "app.py").is_file()

    importlib.invalidate_caches()
    tables_module = importlib.import_module("shop_api.tables")
    app_module = importlib.import_module("shop_api.app")

    # Stand-in for "dmt apply": create the tables the generated package declares.
    tables_module.metadata.create_all(ctx["admin"])
    TABLES = tables_module.TABLES
    with ctx["admin"].begin() as conn:
        conn.execute(TABLES["app_user"].insert(), [
            {"user_id": 1, "handle": "ada", "email": "ada@example.com", "is_operator": True},
            {"user_id": 2, "handle": "bo", "email": "bo@example.com", "is_operator": False},
        ])
        conn.execute(TABLES["category"].insert(), [
            {"code": "book", "name": "Books"},
            {"code": "record", "name": "Records"},
        ])
        conn.execute(TABLES["product"].insert(), [
            {"product_id": 1, "slug": "atlas", "name": "Atlas", "category": "book", "stock": 1},
            {"product_id": 2, "slug": "blue", "name": "Blue", "category": "record", "stock": 5},
            {"product_id": 3, "slug": "comet", "name": "Comet", "category": "book", "stock": 5},
        ])
        conn.execute(TABLES["price_reading"].insert(), [
            {"product_id": 1, "reading_date": datetime.date(2026, 1, 1), "price": 10},
            {"product_id": 1, "reading_date": datetime.date(2026, 2, 1), "price": 12},
        ])

    def current_user(x_user: Optional[str] = Header(default=None)):
        return int(x_user) if x_user is not None else None

    app = app_module.create_app(
        ctx["url"],
        current_user=current_user,
        settings={"limits": [
            {"category": "book", "orders": 1},
            {"category": "record", "orders": 2},
        ]},
        clock=fixed_clock,
        lock_timeout=0.5,
    )
    return app, sqlalchemy


def test_cs_api_006_held_lock_answers_busy_then_order_succeeds(postgres_project):
    from fastapi.testclient import TestClient

    app, sqlalchemy = _build_app(postgres_project)
    schema = postgres_project["schema"]

    holder_engine = sqlalchemy.create_engine(postgres_project["url"])
    holder = holder_engine.connect()
    holder_tx = holder.begin()
    released = False
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    try:
        holder.execute(sqlalchemy.text(
            "LOCK TABLE " + _quoted(schema) + "." + _quoted("orders")
            + " IN SHARE ROW EXCLUSIVE MODE"
        ))

        with TestClient(app) as client:
            started = time.monotonic()
            future = executor.submit(
                client.post, "/products/blue/orders", headers={"X-User": "2"}
            )
            try:
                busy = future.result(timeout=30)
            except concurrent.futures.TimeoutError:
                holder_tx.rollback()
                released = True
                future.result(timeout=30)
                pytest.fail("POST /products/blue/orders waited on the lock instead of timing out")
            elapsed = time.monotonic() - started

            assert busy.status_code == 503, busy.text
            assert busy.json() == {"error": "busy"}
            # lock_timeout 0.5 was honoured, not the 5 second default.
            assert elapsed < 4.5

            listing = client.get("/products")
            assert listing.status_code == 200, listing.text
            slugs = sorted(row["slug"] for row in listing.json())
            assert slugs == ["atlas", "blue", "comet"]

            holder_tx.rollback()
            released = True
            holder.close()

            created = client.post("/products/blue/orders", headers={"X-User": "2"})
            assert created.status_code == 201, created.text
            body = created.json()
            assert body["user"] == "bo"
            assert body["product"] == "blue"
    finally:
        if not released:
            try:
                holder_tx.rollback()
            except Exception:
                pass
        try:
            holder.close()
        except Exception:
            pass
        executor.shutdown(wait=True)
        holder_engine.dispose()
        app.state.engine.dispose()

    orders = importlib.import_module("shop_api.tables").TABLES["orders"]
    with postgres_project["admin"].connect() as conn:
        rows = conn.execute(sqlalchemy.select(orders)).mappings().all()
    assert len(rows) == 1
    assert rows[0]["user_id"] == 2
    assert rows[0]["product_id"] == 2