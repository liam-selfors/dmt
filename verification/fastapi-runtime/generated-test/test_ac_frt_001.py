# hotdocs-criterion: sha256:6bf06a1f354935fa48c0c5ac1ba587ea53d348663a99e487f409616c2d6db057
import importlib.util
import json
import os
import sys
import uuid

import pytest
import pydantic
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


def _load_runtime(tmp_path):
    source = fastapi_runtime.runtime_source()
    directory = tmp_path / "runtime_module"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "runtime.py"
    path.write_text(source, encoding="utf-8")
    return load_module(str(path), "runtime")


def _ddl(schema):
    return [
        "CREATE SCHEMA " + schema,
        "CREATE TABLE " + schema + ".app_user ("
        "user_id bigint PRIMARY KEY, "
        "handle varchar(40))",
        "CREATE TABLE " + schema + ".product ("
        "product_id bigint PRIMARY KEY, "
        "slug varchar(80) NOT NULL UNIQUE, "
        "stock integer NOT NULL CHECK (stock >= 0))",
        "CREATE TABLE " + schema + ".orders ("
        "user_id bigint, "
        "product_id bigint, "
        "PRIMARY KEY (user_id, product_id), "
        "CONSTRAINT fk_orders_product FOREIGN KEY (product_id) REFERENCES "
        + schema + ".product (product_id))",
        "INSERT INTO " + schema + ".app_user (user_id, handle) VALUES (1, 'ada')",
        "INSERT INTO " + schema + ".app_user (user_id, handle) VALUES (2, 'bo')",
        "INSERT INTO " + schema + ".product (product_id, slug, stock) VALUES (1, 'atlas', 1)",
        "INSERT INTO " + schema + ".product (product_id, slug, stock) VALUES (2, 'blue', 5)",
    ]


def _tables(schema):
    metadata = sa.MetaData(schema=schema)
    app_user = sa.Table(
        "app_user",
        metadata,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column("handle", sa.String(40)),
    )
    product = sa.Table(
        "product",
        metadata,
        sa.Column("product_id", sa.BigInteger, primary_key=True),
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
        sa.Column("stock", sa.Integer, nullable=False),
    )
    orders = sa.Table(
        "orders",
        metadata,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column("product_id", sa.BigInteger, primary_key=True),
        sa.ForeignKeyConstraint(
            ["product_id"],
            [schema + ".product.product_id"],
            name="fk_orders_product",
        ),
    )
    return {"app_user": app_user, "product": product, "orders": orders}


@pytest.fixture(params=["duckdb", "postgresql"])
def database(request, tmp_path):
    if request.param == "duckdb":
        pytest.importorskip("duckdb_engine")
        url = "duckdb:///" + str(tmp_path / "db.duckdb")
        schema = "frt_" + uuid.uuid4().hex[:12]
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
    finally:
        engine.dispose()

    state = {"url": url, "schema": schema, "runtime": None}
    yield state

    runtime = state["runtime"]
    if runtime is not None:
        try:
            runtime.engine.dispose()
        except Exception:
            pass
    engine = sa.create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(sa.text("DROP SCHEMA IF EXISTS " + schema + " CASCADE"))
    except Exception:
        pass
    finally:
        engine.dispose()


def _make_runtime(module, database):
    schema = database["schema"]
    runtime = module.Runtime(
        database["url"],
        tables=_tables(schema),
        references={(schema, "orders", "fk_orders_product"): "unknown_product"},
        user=("app_user", "user_id"),
    )
    database["runtime"] = runtime
    return runtime


def _status(response):
    if isinstance(response, dict):
        return response["status"]
    for name in ("status_code", "status"):
        value = getattr(response, name, None)
        if isinstance(value, int):
            return value
    raise AssertionError("response has no status: " + repr(response))


def _payload(response):
    if isinstance(response, dict):
        body = response.get("body")
    else:
        body = getattr(response, "body", None)
    if body is None:
        return None
    if isinstance(body, (bytes, bytearray, memoryview)):
        body = bytes(body).decode("utf-8")
    if isinstance(body, str):
        if body == "":
            return None
        return json.loads(body)
    return body


def _answer(response):
    status = _status(response)
    payload = _payload(response)
    error = payload.get("error") if isinstance(payload, dict) else None
    return status, error


def test_run_order_of_checks_and_context(tmp_path, database):
    module = _load_runtime(tmp_path)
    runtime = _make_runtime(module, database)

    records = []

    def work(ctx):
        records.append(
            {
                "user": ctx.user,
                "handle": ctx.user["handle"],
                "stock": ctx.path["product"]["stock"],
                "body": ctx.body,
            }
        )
        orders = ctx.tables["orders"]
        ctx.connection.execute(
            orders.insert().values(
                user_id=ctx.user["user_id"],
                product_id=ctx.path["product"]["product_id"],
            )
        )
        return {}

    def guard(user):
        return user is not None and user["handle"] == "ada"

    route = module.Route(
        "buy",
        work,
        write=True,
        lookups=(module.Lookup("product", (("slug", "slug"),), "unknown_product"),),
        guard=guard,
        returns=pydantic.TypeAdapter(dict),
    )

    first = runtime.run(route, user=2, path={"slug": "atlas"})
    second = runtime.run(route, user=1, path={"slug": "none"})
    third = runtime.run(route, user=99, path={"slug": "atlas"})
    fourth = runtime.run(route, user=1, path={"slug": "atlas"}, body={"a": 1})

    assert _answer(first) == (403, "forbidden")
    assert _answer(second) == (404, "unknown_product")
    assert _answer(third) == (401, "not_signed_in")
    assert _status(fourth) == 200

    assert len(records) == 1
    record = records[0]
    assert record["handle"] == "ada"
    assert record["user"]["handle"] == "ada"
    assert record["stock"] == 1
    assert record["body"] == {"a": 1}

    with pytest.raises(TypeError):
        record["user"]["handle"] = "eve"

    schema = database["schema"]
    with runtime.engine.connect() as connection:
        count = connection.execute(
            sa.text("SELECT count(*) FROM " + schema + ".orders")
        ).scalar()
    assert count == 1

    public = module.Route(
        "me",
        lambda ctx: {"user": ctx.user},
        access="anyone",
        returns=pydantic.TypeAdapter(dict),
    )

    for key in (99, None):
        response = runtime.run(public, user=key)
        assert _status(response) == 200
        payload = _payload(response)
        assert isinstance(payload, dict)
        assert "user" in payload
        assert payload["user"] is None