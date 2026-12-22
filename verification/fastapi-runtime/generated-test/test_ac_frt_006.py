# hotdocs-criterion: sha256:4f11066885cf34e2aa30bcfca275ef198289bd7f508eaac624d1d11df1e997da
"""AC-FRT-006: a write that loses a serialization conflict is retried with a
fresh Context, at most three attempts, then answers 503 busy; a pool timeout
answers 503 busy at once."""

import importlib.util
import json
import logging
import os
import sys
import uuid

import pydantic
import pytest
import sqlalchemy as sa

import fastapi_runtime


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


POSTGRES_ENV_VARS = (
    "DMT_TEST_POSTGRES_URL",
    "TEST_POSTGRES_URL",
    "POSTGRES_URL",
    "DATABASE_URL",
)


def postgres_url():
    for name in POSTGRES_ENV_VARS:
        value = os.environ.get(name)
        if value and value.startswith("postgres"):
            if value.startswith("postgres://"):
                value = "postgresql://" + value[len("postgres://"):]
            return value
    return None


@pytest.fixture(scope="module")
def runtime_module(tmp_path_factory):
    directory = tmp_path_factory.mktemp("frt006_runtime")
    path = directory / "runtime.py"
    path.write_text(fastapi_runtime.runtime_source(), encoding="utf-8")
    return load_module(str(path), "runtime")


def ddl(schema):
    return [
        "CREATE SCHEMA " + schema,
        "CREATE TABLE " + schema + ".app_user ("
        "user_id BIGINT PRIMARY KEY, handle VARCHAR(40))",
        "INSERT INTO " + schema + ".app_user (user_id, handle) VALUES "
        "(1, 'ada'), (2, 'bo')",
        "CREATE TABLE " + schema + ".product ("
        "product_id BIGINT PRIMARY KEY, "
        "slug VARCHAR(80) UNIQUE NOT NULL, "
        "stock INTEGER NOT NULL CHECK (stock >= 0))",
        "INSERT INTO " + schema + ".product (product_id, slug, stock) VALUES "
        "(1, 'atlas', 1), (2, 'blue', 5)",
        "CREATE TABLE " + schema + ".orders ("
        "user_id BIGINT, product_id BIGINT, "
        "PRIMARY KEY (user_id, product_id), "
        "CONSTRAINT fk_orders_product FOREIGN KEY (product_id) "
        "REFERENCES " + schema + ".product (product_id))",
    ]


@pytest.fixture(params=["duckdb", "postgresql"])
def database(request, tmp_path):
    schema = "frt006_" + uuid.uuid4().hex[:10]
    if request.param == "duckdb":
        url = "duckdb:///" + str(tmp_path / "db.duckdb")
    else:
        url = postgres_url()
        if url is None:
            pytest.skip("no PostgreSQL URL in " + ", ".join(POSTGRES_ENV_VARS))
    setup = sa.create_engine(url)
    try:
        with setup.begin() as connection:
            for statement in ddl(schema):
                connection.execute(sa.text(statement))
    finally:
        setup.dispose()
    yield url, schema
    if request.param == "postgresql":
        teardown = sa.create_engine(url)
        try:
            with teardown.begin() as connection:
                connection.execute(sa.text("DROP SCHEMA " + schema + " CASCADE"))
        finally:
            teardown.dispose()


def make_tables(schema):
    metadata = sa.MetaData(schema=schema)
    app_user = sa.Table(
        "app_user", metadata,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column("handle", sa.String(40)),
    )
    product = sa.Table(
        "product", metadata,
        sa.Column("product_id", sa.BigInteger, primary_key=True),
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
        sa.Column("stock", sa.Integer, nullable=False),
    )
    orders = sa.Table(
        "orders", metadata,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column(
            "product_id", sa.BigInteger,
            sa.ForeignKey(product.c.product_id, name="fk_orders_product"),
            primary_key=True,
        ),
    )
    return {"app_user": app_user, "product": product, "orders": orders}


@pytest.fixture
def make_runtime(runtime_module, database):
    url, schema = database
    made = []

    def make(engine_options=None):
        kwargs = dict(
            tables=make_tables(schema),
            user=("app_user", "user_id"),
            references={(schema, "orders", "fk_orders_product"): "unknown_product"},
        )
        if engine_options is not None:
            kwargs["engine_options"] = engine_options
        runtime = runtime_module.Runtime(url, **kwargs)
        made.append(runtime)
        return runtime

    yield make
    for runtime in made:
        runtime.engine.dispose()


def answer(response):
    status = getattr(response, "status_code", None)
    if status is None:
        status = field(response, "status")
    body = getattr(response, "body", None)
    data = None
    if isinstance(body, (bytes, bytearray)):
        data = json.loads(bytes(body).decode("utf-8")) if body else None
    elif isinstance(body, str):
        data = json.loads(body) if body else None
    else:
        data = body
    error = None
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict):
            error = error.get("code", error)
    return status, error


def stock_of_product_2(runtime):
    product = make_tables_for(runtime)["product"]
    with runtime.engine.connect() as connection:
        return connection.execute(
            sa.select(product.c.stock).where(product.c.product_id == 2)
        ).scalar_one()


_TABLES_BY_RUNTIME = {}


def make_tables_for(runtime):
    return _TABLES_BY_RUNTIME[id(runtime)]


def decrement_route(runtime_module, runtime, tables, interfere_on):
    """A write route without a lock: read stock of product 2, set it to that less one."""
    _TABLES_BY_RUNTIME[id(runtime)] = tables
    product = tables["product"]
    contexts = []

    def interfere():
        with runtime.engine.begin() as other:
            other.execute(
                sa.update(product)
                .where(product.c.product_id == 2)
                .values(stock=product.c.stock + 10)
            )

    def work(ctx):
        contexts.append(ctx)
        attempt = len(contexts)
        table = field(ctx, "tables")["product"]
        stock = ctx.connection.execute(
            sa.select(table.c.stock).where(table.c.product_id == 2)
        ).scalar_one()
        if interfere_on(attempt):
            interfere()
        ctx.connection.execute(
            sa.update(table).where(table.c.product_id == 2).values(stock=stock - 1)
        )
        return {"stock": stock - 1}

    route = runtime_module.Route(
        name="decrement_stock",
        work=work,
        write=True,
        returns=pydantic.TypeAdapter(dict),
    )
    return route, contexts


def test_conflict_on_first_attempt_is_retried_with_a_fresh_context(
    runtime_module, database, make_runtime
):
    _, schema = database
    runtime = make_runtime()
    route, contexts = decrement_route(
        runtime_module, runtime, make_tables(schema), lambda attempt: attempt == 1
    )

    response = runtime.run(route, user=1)

    status, _ = answer(response)
    assert status == 200
    assert len(contexts) == 2
    assert contexts[0] is not contexts[1]
    # 5, plus the other connection's +10, less one from the retried write.
    assert stock_of_product_2(runtime) == 14


def test_conflict_on_every_attempt_answers_busy_after_three(
    runtime_module, database, make_runtime, caplog
):
    _, schema = database
    runtime = make_runtime()
    route, contexts = decrement_route(
        runtime_module, runtime, make_tables(schema), lambda attempt: True
    )

    with caplog.at_level(logging.DEBUG):
        response = runtime.run(route, user=1)

    assert answer(response) == (503, "busy")
    assert len(contexts) == 3
    assert len({id(ctx) for ctx in contexts}) == 3
    errors = [record for record in caplog.records if record.levelno >= logging.ERROR]
    assert errors == []
    # Every attempt's own write was rolled back; the three other commits stand.
    assert stock_of_product_2(runtime) == 35


def test_pool_timeout_answers_busy(runtime_module, database, make_runtime):
    _, schema = database
    runtime = make_runtime(
        engine_options={"pool_size": 1, "max_overflow": 0, "pool_timeout": 0.2}
    )
    route, contexts = decrement_route(
        runtime_module, runtime, make_tables(schema), lambda attempt: False
    )

    held = runtime.engine.connect()
    try:
        response = runtime.run(route, user=1)
    finally:
        held.close()

    assert answer(response) == (503, "busy")
    assert contexts == []