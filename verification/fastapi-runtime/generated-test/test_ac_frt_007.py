# hotdocs-criterion: sha256:d6a6f666823797308707a7db393f3b6684d17b660a52b54d6b943d2dd74d5a09
import importlib.util
import json
import os
import sys
import uuid

import pytest
import sqlalchemy as sa
from pydantic import TypeAdapter

import fastapi_runtime


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _postgres_url():
    for name in (
        "DMT_TEST_POSTGRES_URL",
        "TEST_POSTGRES_URL",
        "POSTGRES_TEST_URL",
        "DMT_POSTGRES_URL",
        "POSTGRES_URL",
        "PG_URL",
        "DATABASE_URL",
    ):
        value = os.environ.get(name)
        if value and value.startswith("postgres"):
            if value.startswith("postgres://"):
                value = "postgresql://" + value[len("postgres://"):]
            return value
    return None


@pytest.fixture
def runtime_module(tmp_path):
    path = tmp_path / "runtime.py"
    path.write_text(fastapi_runtime.runtime_source())
    name = "runtime_ac_frt_007_" + uuid.uuid4().hex
    module = load_module(path, name)
    yield module
    sys.modules.pop(name, None)


@pytest.fixture
def pg_schema():
    url = _postgres_url()
    if url is None:
        pytest.skip("no PostgreSQL URL configured")
    schema = "frt007_" + uuid.uuid4().hex[:12]
    engine = sa.create_engine(url)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE SCHEMA " + schema)
            conn.exec_driver_sql(
                "CREATE TABLE " + schema + ".app_user ("
                "user_id bigint PRIMARY KEY, handle varchar(40))"
            )
            conn.exec_driver_sql(
                "INSERT INTO " + schema + ".app_user VALUES (1, 'ada'), (2, 'bo')"
            )
            conn.exec_driver_sql(
                "CREATE TABLE " + schema + ".product ("
                "product_id bigint PRIMARY KEY, "
                "slug varchar(80) UNIQUE NOT NULL, "
                "stock integer NOT NULL CHECK (stock >= 0))"
            )
            conn.exec_driver_sql(
                "INSERT INTO " + schema + ".product VALUES (1, 'atlas', 1), (2, 'blue', 5)"
            )
            conn.exec_driver_sql(
                "CREATE TABLE " + schema + ".orders ("
                "user_id bigint, product_id bigint, "
                "CONSTRAINT fk_orders_product FOREIGN KEY (product_id) "
                "REFERENCES " + schema + ".product (product_id), "
                "PRIMARY KEY (user_id, product_id))"
            )
    except Exception:
        engine.dispose()
        raise
    yield url, schema, engine
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP SCHEMA " + schema + " CASCADE")
    engine.dispose()


def _tables(schema):
    md = sa.MetaData()
    app_user = sa.Table(
        "app_user", md,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column("handle", sa.String(40)),
        schema=schema,
    )
    product = sa.Table(
        "product", md,
        sa.Column("product_id", sa.BigInteger, primary_key=True),
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
        sa.Column("stock", sa.Integer, nullable=False),
        schema=schema,
    )
    orders = sa.Table(
        "orders", md,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column("product_id", sa.BigInteger,
                  sa.ForeignKey(product.c.product_id, name="fk_orders_product"),
                  primary_key=True),
        schema=schema,
    )
    return {"app_user": app_user, "product": product, "orders": orders}


def _snapshot(engine, schema):
    out = {}
    with engine.connect() as conn:
        for name, order in (
            ("app_user", "user_id"),
            ("product", "product_id"),
            ("orders", "user_id, product_id"),
        ):
            rows = conn.exec_driver_sql(
                "SELECT * FROM " + schema + "." + name + " ORDER BY " + order
            ).fetchall()
            out[name] = [tuple(r) for r in rows]
    return out


def _answer(response):
    status = field(response, "status_code")
    body = field(response, "body")
    if isinstance(body, (bytes, bytearray)):
        body = body.decode("utf-8")
    if isinstance(body, str):
        body = json.loads(body)
    error = field(body, "error")
    if not isinstance(error, str):
        error = field(error, "code")
    return status, error


def _insert_user_again(ctx):
    t = ctx.tables["app_user"]
    ctx.connection.execute(sa.insert(t).values(user_id=1, handle="again"))
    return {}


def _insert_order_99(ctx):
    t = ctx.tables["orders"]
    ctx.connection.execute(sa.insert(t).values(user_id=1, product_id=99))
    return {}


def _delete_product_with_order(ctx):
    orders = ctx.tables["orders"]
    product = ctx.tables["product"]
    ctx.connection.execute(sa.insert(orders).values(user_id=1, product_id=1))
    ctx.connection.execute(sa.delete(product).where(product.c.product_id == 1))
    return {}


def _insert_null_slug(ctx):
    t = ctx.tables["product"]
    ctx.connection.execute(sa.insert(t).values(product_id=3, slug=None, stock=1))
    return {}


def _update(**values):
    def work(ctx):
        t = ctx.tables["product"]
        ctx.connection.execute(
            sa.update(t).where(t.c.product_id == 1).values(**values)
        )
        return {}
    return work


def test_postgres_errors_answered_by_sqlstate(runtime_module, pg_schema):
    url, schema, engine = pg_schema
    rt_mod = runtime_module
    tables = _tables(schema)
    references = {(schema, "orders", "fk_orders_product"): "unknown_product"}

    runtime = rt_mod.Runtime(
        url, tables=tables, references=references, user=("app_user", "user_id")
    )
    bare = rt_mod.Runtime(url, tables=tables, user=("app_user", "user_id"))

    def route(name, work):
        return rt_mod.Route(
            name, work, write=True, returns=TypeAdapter(dict)
        )

    cases = [
        (runtime, route("user_again", _insert_user_again), (409, "conflict")),
        (runtime, route("order_99", _insert_order_99), (422, "unknown_product")),
        (bare, route("order_99_bare", _insert_order_99), (422, "unknown_reference")),
        (runtime, route("delete_used", _delete_product_with_order), (409, "in_use")),
        (runtime, route("null_slug", _insert_null_slug), (422, "check_failed")),
        (runtime, route("negative_stock", _update(stock=-1)), (422, "check_failed")),
        (runtime, route("huge_stock", _update(stock=2 ** 40)), (422, "invalid_field")),
        (runtime, route("long_slug", _update(slug="s" * 100)), (422, "invalid_field")),
        (runtime, route("nul_slug", _update(slug="a\x00b")), (422, "invalid_field")),
    ]

    try:
        before = _snapshot(engine, schema)
        answers = []
        for rt, r, _ in cases:
            answers.append(_answer(rt.run(r, user=1)))
        after = _snapshot(engine, schema)
    finally:
        runtime.engine.dispose()
        bare.engine.dispose()

    assert answers == [expected for _, _, expected in cases]
    assert after == before