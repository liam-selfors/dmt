# hotdocs-criterion: sha256:00fbcb7b7e632eec6373e3a72a56576d082ac6f25447ca84d206d90c6cb2bf40
"""CS-API-004: POST /products/blue/stock checks its guard and its body.

Given, for each of a duckdb target and a postgres target, the app
When POST /products/blue/stock is sent as user 2 with {"amount": 2}, as
  user 1 with {"amount": 0}, as user 1 with {"amount": 2, "stock": 9}
  and as user 1 with {"amount": 2}
Then the answers are 403 forbidden, 422 invalid_field, 422 invalid_field
  and 200 with stock 7, and each 422 has a detail list that names the
  field at fault
"""

import datetime
import importlib
import importlib.util
import json
import os
import sys
import uuid
from pathlib import Path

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


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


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
    "def order_product(ctx):\n"
    "    o = ctx.tables['orders']\n"
    "    p = ctx.tables['product']\n"
    "    prod = ctx.path['product']\n"
    "    user = ctx.user\n"
    "    conn = ctx.connection\n"
    "    rows = conn.execute(\n"
    "        sa.select(o.c.user_id).where(o.c.product_id == prod['product_id'])\n"
    "    ).all()\n"
    "    if any(r[0] == user['user_id'] for r in rows):\n"
    "        raise ctx.refuse('already_ordered')\n"
    "    if len(rows) >= prod['stock']:\n"
    "        raise SoldOut()\n"
    "    limit = None\n"
    "    for m in ctx.settings['limits']:\n"
    "        if m['category'] == prod['category']:\n"
    "            limit = m['orders']\n"
    "    if limit is not None:\n"
    "        n = conn.execute(\n"
    "            sa.select(sa.func.count())\n"
    "            .select_from(o.join(p, o.c.product_id == p.c.product_id))\n"
    "            .where(o.c.user_id == user['user_id'])\n"
    "            .where(p.c.category == prod['category'])\n"
    "        ).scalar()\n"
    "        if n >= limit:\n"
    "            raise ctx.refuse('too_many')\n"
    "    today = ctx.today()\n"
    "    conn.execute(o.insert().values(user_id=user['user_id'],\n"
    "                                   product_id=prod['product_id'],\n"
    "                                   ordered_on=today))\n"
    "    return {'user': user['handle'], 'product': prod['slug'], 'ordered_on': today}\n"
    "\n"
    "\n"
    "def restock(ctx):\n"
    "    p = ctx.tables['product']\n"
    "    prod = ctx.path['product']\n"
    "    conn = ctx.connection\n"
    "    conn.execute(\n"
    "        p.update().where(p.c.product_id == prod['product_id'])\n"
    "        .values(stock=p.c.stock + ctx.body['amount'])\n"
    "    )\n"
    "    stock = conn.execute(\n"
    "        sa.select(p.c.stock).where(p.c.product_id == prod['product_id'])\n"
    "    ).scalar()\n"
    "    return {'product': prod['slug'], 'stock': stock}\n"
    "\n"
    "\n"
    "def clear_out(ctx):\n"
    "    o = ctx.tables['orders']\n"
    "    p = ctx.tables['product']\n"
    "    prod = ctx.path['product']\n"
    "    conn = ctx.connection\n"
    "    conn.execute(o.delete().where(o.c.product_id == prod['product_id']))\n"
    "    conn.execute(p.update().where(p.c.product_id == prod['product_id']).values(stock=0))\n"
    "    return {'product': prod['slug'], 'stock': 0}\n"
    "\n"
    "\n"
    "def move_product(ctx):\n"
    "    p = ctx.tables['product']\n"
    "    prod = ctx.path['product']\n"
    "    ctx.connection.execute(\n"
    "        p.update().where(p.c.product_id == prod['product_id'])\n"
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


def _candidate_apply_paths():
    seen = set()
    for mod in (export_task, api_compiler, fastapi_routes, fastapi_runtime,
                fastapi_exporter, fastapi_models, api_types):
        file = getattr(mod, "__file__", None)
        if not file:
            continue
        for parent in Path(file).resolve().parents:
            for base in (parent / "gen" / "apply-task", parent / "apply-task"):
                key = str(base)
                if key in seen:
                    continue
                seen.add(key)
                flat = base / "apply_task.py"
                pkg = base / "apply_task" / "__init__.py"
                if flat.is_file():
                    yield flat
                elif pkg.is_file():
                    yield pkg


def _find_apply_task():
    try:
        mod = importlib.import_module("apply_task")
        if hasattr(mod, "main"):
            return mod
    except Exception:
        pass
    for path in _candidate_apply_paths():
        existing = sys.modules.get("apply_task")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing
            except Exception:
                pass
        try:
            return load_module(str(path), "apply_task")
        except Exception:
            continue
    return None


def _sqlalchemy_url(kind, project, dsn):
    if kind == "duckdb":
        return "duckdb:///" + str(project / "dev.duckdb")
    if dsn.startswith("postgres://"):
        return "postgresql://" + dsn[len("postgres://"):]
    return dsn


def _purge(prefix):
    for name in list(sys.modules):
        if name == prefix or name.startswith(prefix + "."):
            del sys.modules[name]


def _current_user_dependency():
    from fastapi import Request

    def current_user(request: Request):
        value = request.headers.get("X-User")
        if value is None or value == "":
            return None
        return int(value)

    return current_user


def _fixed_clock():
    return datetime.datetime(2026, 3, 14, 12, 0, 0, tzinfo=datetime.timezone.utc)


@pytest.fixture(params=["duckdb", "postgres"])
def app_env(request, tmp_path):
    kind = request.param
    dsn = os.environ.get(DSN_VAR)
    if kind == "postgres" and not dsn:
        pytest.skip(DSN_VAR + " is not set")

    import sqlalchemy as sa

    project = tmp_path / "project"
    project.mkdir()
    (project / "models").mkdir()
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    schema = "main"
    if kind == "duckdb":
        output = (
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(str(project / "dev.duckdb")) + "\n"
            "      schema: main\n"
        )
    else:
        schema = "dmt_cs_api_004_" + uuid.uuid4().hex[:10]
        output = (
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + repr(dsn) + "\n"
            "      schema: " + repr(schema) + "\n"
        )

    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n" + output
    )
    (project / "models" / "shop.yml").write_text(SHOP_YML)
    (project / "models" / "api.yml").write_text(API_YML)
    (rules_dir / "shop_rules.py").write_text(SHOP_RULES)

    url = _sqlalchemy_url(kind, project, dsn)
    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    sys.path.insert(0, str(rules_dir))
    sys.path.insert(0, str(project))
    _purge("shop_rules")
    _purge("shop_api")

    app = None
    try:
        apply_task = _find_apply_task()
        applied = False
        if apply_task is not None:
            rc = apply_task.main(["apply"] + common)
            assert rc == 0, "dmt apply failed"
            applied = True

        rc = export_task.main(
            ["export", "fastapi", "--out", str(project / "shop_api")] + common
        )
        assert rc == 0, "dmt export fastapi failed"
        assert (project / "shop_api" / "app.py").is_file()

        importlib.invalidate_caches()
        tables_mod = importlib.import_module("shop_api.tables")
        app_mod = importlib.import_module("shop_api.app")

        if not applied:
            setup_engine = sa.create_engine(url)
            try:
                with setup_engine.begin() as conn:
                    if kind == "postgres":
                        conn.execute(sa.text('CREATE SCHEMA IF NOT EXISTS "' + schema + '"'))
                    tables_mod.metadata.create_all(conn)
            finally:
                setup_engine.dispose()

        app = app_mod.create_app(
            url,
            current_user=_current_user_dependency(),
            settings={"limits": [{"category": "book", "orders": 1},
                                 {"category": "record", "orders": 2}]},
            clock=_fixed_clock,
        )

        tables = tables_mod.TABLES
        engine = app.state.engine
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
                {"product_id": 1, "reading_date": datetime.date(2026, 1, 1), "price": 10},
                {"product_id": 1, "reading_date": datetime.date(2026, 2, 1), "price": 12},
            ])

        yield app
    finally:
        if app is not None:
            try:
                app.state.engine.dispose()
            except Exception:
                pass
        if kind == "postgres":
            cleanup = sa.create_engine(url)
            try:
                with cleanup.begin() as conn:
                    conn.execute(sa.text('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE'))
            finally:
                cleanup.dispose()
        _purge("shop_api")
        _purge("shop_rules")
        for entry in (str(project), str(rules_dir)):
            while entry in sys.path:
                sys.path.remove(entry)


def _detail_names(body, name):
    detail = field(body, "detail")
    assert isinstance(detail, list), "detail is not a list: " + repr(detail)
    assert len(detail) >= 1
    return name in json.dumps(detail)


def test_cs_api_004_restock_guard_and_body(app_env):
    from fastapi.testclient import TestClient

    with TestClient(app_env) as client:
        r1 = client.post("/products/blue/stock", json={"amount": 2},
                         headers={"X-User": "2"})
        r2 = client.post("/products/blue/stock", json={"amount": 0},
                         headers={"X-User": "1"})
        r3 = client.post("/products/blue/stock", json={"amount": 2, "stock": 9},
                         headers={"X-User": "1"})
        r4 = client.post("/products/blue/stock", json={"amount": 2},
                         headers={"X-User": "1"})

    assert r1.status_code == 403, r1.text
    assert field(r1.json(), "error") == "forbidden"

    assert r2.status_code == 422, r2.text
    b2 = r2.json()
    assert field(b2, "error") == "invalid_field"
    assert _detail_names(b2, "amount"), r2.text

    assert r3.status_code == 422, r3.text
    b3 = r3.json()
    assert field(b3, "error") == "invalid_field"
    assert _detail_names(b3, "stock"), r3.text

    assert r4.status_code == 200, r4.text
    b4 = r4.json()
    assert field(b4, "stock") == 7
    assert field(b4, "product") == "blue"