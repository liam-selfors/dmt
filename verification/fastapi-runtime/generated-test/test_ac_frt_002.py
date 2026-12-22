# hotdocs-criterion: sha256:691f9e2f7eaf7f9a033778fa274974062d8770816bd4848b0a0683d330fd3c50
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
        "DMT_POSTGRES_URL",
        "TEST_POSTGRES_URL",
        "POSTGRES_URL",
        "DATABASE_URL",
    ):
        value = os.environ.get(name)
        if value and value.startswith("postgres"):
            if value.startswith("postgres://"):
                value = "postgresql://" + value[len("postgres://"):]
            return value
    return None


@pytest.fixture(scope="module")
def runtime_module(tmp_path_factory):
    directory = tmp_path_factory.mktemp("frt_runtime")
    path = directory / "runtime.py"
    path.write_text(fastapi_runtime.runtime_source())
    return load_module(path, "runtime")


def _ddl(schema):
    return [
        "CREATE SCHEMA " + schema,
        "CREATE TABLE " + schema + ".app_user ("
        "user_id BIGINT PRIMARY KEY, handle VARCHAR(40))",
        "INSERT INTO " + schema + ".app_user VALUES (1, 'ada'), (2, 'bo')",
        "CREATE TABLE " + schema + ".product ("
        "product_id BIGINT PRIMARY KEY, "
        "slug VARCHAR(80) UNIQUE NOT NULL, "
        "stock INTEGER NOT NULL CHECK (stock >= 0))",
        "INSERT INTO " + schema + ".product VALUES (1, 'atlas', 1), (2, 'blue', 5)",
        "CREATE TABLE " + schema + ".orders ("
        "user_id BIGINT, product_id BIGINT, "
        "PRIMARY KEY (user_id, product_id), "
        "CONSTRAINT fk_orders_product FOREIGN KEY (product_id) "
        "REFERENCES " + schema + ".product (product_id))",
    ]


def _tables(schema):
    metadata = sa.MetaData()
    app_user = sa.Table(
        "app_user",
        metadata,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column("handle", sa.String(40)),
        schema=schema,
    )
    product = sa.Table(
        "product",
        metadata,
        sa.Column("product_id", sa.BigInteger, primary_key=True),
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
        sa.Column("stock", sa.Integer, nullable=False),
        schema=schema,
    )
    orders = sa.Table(
        "orders",
        metadata,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column(
            "product_id",
            sa.BigInteger,
            sa.ForeignKey(product.c.product_id, name="fk_orders_product"),
            primary_key=True,
        ),
        schema=schema,
    )
    return {"app_user": app_user, "product": product, "orders": orders}


@pytest.fixture(params=["duckdb", "postgresql"])
def database(request, tmp_path):
    if request.param == "duckdb":
        pytest.importorskip("duckdb_engine")
        url = "duckdb:///" + str(tmp_path / "db.duckdb")
        schema = "frt_" + uuid.uuid4().hex[:12]
        engine = sa.create_engine(url)
        with engine.begin() as connection:
            for statement in _ddl(schema):
                connection.execute(sa.text(statement))
        engine.dispose()
        yield url, schema
        # The DuckDB file lives in tmp_path and goes away with it.
    else:
        url = _postgres_url()
        if url is None:
            pytest.skip("no PostgreSQL database configured")
        schema = "frt_" + uuid.uuid4().hex[:12]
        engine = sa.create_engine(url)
        try:
            with engine.begin() as connection:
                for statement in _ddl(schema):
                    connection.execute(sa.text(statement))
        except Exception as exc:
            engine.dispose()
            pytest.skip("PostgreSQL unavailable: " + repr(exc))
        engine.dispose()
        yield url, schema
        engine = sa.create_engine(url)
        with engine.begin() as connection:
            connection.execute(sa.text("DROP SCHEMA " + schema + " CASCADE"))
        engine.dispose()


def _body_bytes(response):
    body = field(response, "body")
    if body is None:
        return b""
    if isinstance(body, str):
        return body.encode()
    return bytes(body)


def _status(response):
    return field(response, "status_code")


def _content_type(response):
    headers = field(response, "headers")
    value = headers.get("content-type")
    if value is None:
        value = headers.get("Content-Type")
    if value is None:
        value = getattr(response, "media_type", None)
    return value or ""


def _error(response):
    payload = json.loads(_body_bytes(response))
    error = field(payload, "error")
    if isinstance(error, dict):
        return error.get("code")
    return error


def _order_count(engine, tables):
    with engine.connect() as connection:
        return connection.execute(
            sa.select(sa.func.count()).select_from(tables["orders"])
        ).scalar_one()


def _clear_orders(engine, tables):
    with engine.begin() as connection:
        connection.execute(tables["orders"].delete())


def test_returns_validation_and_status(runtime_module, database):
    url, schema = database
    tables = _tables(schema)
    rt = runtime_module.Runtime(
        url,
        tables=tables,
        references={(schema, "orders", "fk_orders_product"): "unknown_product"},
        user=("app_user", "user_id"),
    )
    try:
        def make_work(value):
            def work(ctx):
                ctx.connection.execute(
                    ctx.tables["orders"].insert().values(user_id=1, product_id=1)
                )
                return value

            return work

        Route = runtime_module.Route

        # 1. returns dict[str, int], status 201, value {"n": 1}
        route = Route(
            "make_order_ok",
            make_work({"n": 1}),
            write=True,
            returns=TypeAdapter(dict[str, int]),
            status=201,
        )
        response = rt.run(route, user=1)
        assert _status(response) == 201
        assert json.loads(_body_bytes(response)) == {"n": 1}
        assert _content_type(response).startswith("application/json")
        assert _order_count(rt.engine, tables) == 1
        _clear_orders(rt.engine, tables)

        # 2. returns dict[str, int], status 201, value {"n": "x"}
        route = Route(
            "make_order_bad_value",
            make_work({"n": "x"}),
            write=True,
            returns=TypeAdapter(dict[str, int]),
            status=201,
        )
        response = rt.run(route, user=1)
        assert _status(response) == 500
        assert _error(response) == "internal_error"
        assert _order_count(rt.engine, tables) == 0

        # 3. no returns, value None
        route = Route("make_order_none", make_work(None), write=True)
        response = rt.run(route, user=1)
        assert _status(response) == 204
        assert _body_bytes(response) == b""
        assert _order_count(rt.engine, tables) == 1
        _clear_orders(rt.engine, tables)

        # 4. no returns, value {"n": 1}
        route = Route("make_order_unexpected", make_work({"n": 1}), write=True)
        response = rt.run(route, user=1)
        assert _status(response) == 500
        assert _error(response) == "internal_error"
        assert _order_count(rt.engine, tables) == 0
    finally:
        rt.engine.dispose()