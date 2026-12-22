# hotdocs-criterion: sha256:8e7bd7b1db5a00d0e0664aab9555c60c94b71b9159049a0da92bfd677eea5cf1
import importlib.util
import json
import logging
import sys

import fastapi
import pydantic
import pytest
import sqlalchemy
import sqlalchemy.exc
from sqlalchemy import BigInteger, Column, Integer, MetaData, String, Table, text

import fastapi_runtime


ROUTE_NAME = "buy_order_frt003"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_tables():
    md = MetaData()
    app_user = Table(
        "app_user", md,
        Column("user_id", BigInteger, primary_key=True),
        Column("handle", String(40)),
    )
    product = Table(
        "product", md,
        Column("product_id", BigInteger, primary_key=True),
        Column("slug", String(80), nullable=False, unique=True),
        Column("stock", Integer, nullable=False),
    )
    orders = Table(
        "orders", md,
        Column("user_id", BigInteger, primary_key=True),
        Column("product_id", BigInteger, primary_key=True),
    )
    return {"app_user": app_user, "product": product, "orders": orders}


@pytest.fixture
def runtime_module(tmp_path):
    source = fastapi_runtime.runtime_source()
    d = tmp_path / "rt"
    d.mkdir()
    p = d / "runtime.py"
    p.write_text(source)
    return load_module(str(p), "runtime")


@pytest.fixture
def database_url(tmp_path):
    db = tmp_path / "db.duckdb"
    url = "duckdb:///" + str(db)
    engine = sqlalchemy.create_engine(url)
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE app_user (user_id BIGINT PRIMARY KEY, handle VARCHAR(40))"
        ))
        conn.execute(text(
            "CREATE TABLE product (product_id BIGINT PRIMARY KEY, "
            "slug VARCHAR(80) UNIQUE NOT NULL, "
            "stock INTEGER NOT NULL CHECK (stock >= 0))"
        ))
        conn.execute(text(
            "CREATE TABLE orders (user_id BIGINT, product_id BIGINT, "
            "PRIMARY KEY (user_id, product_id), "
            "CONSTRAINT fk_orders_product FOREIGN KEY (product_id) "
            "REFERENCES product (product_id))"
        ))
        conn.execute(text("INSERT INTO app_user VALUES (1, 'ada'), (2, 'bo')"))
        conn.execute(text("INSERT INTO product VALUES (1, 'atlas', 1), (2, 'blue', 5)"))
    engine.dispose()
    return url


class OwnGone(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.code = "gone"


def _raiser(kind):
    def raise_it(ctx):
        if kind == "sold_out":
            raise ctx.refuse("sold_out")
        if kind == "own_gone":
            raise OwnGone("own gone text")
        if kind == "other":
            raise ctx.refuse("other")
        if kind == "value_error":
            raise ValueError("secret text")
        if kind == "http":
            raise fastapi.HTTPException(418)
        if kind == "sqlalchemy":
            raise sqlalchemy.exc.InvalidRequestError("x", code="gone")
        raise AssertionError("unknown kind")
    return raise_it


def test_ac_frt_003_refusals_and_internal_errors(runtime_module, database_url, caplog):
    rt_mod = runtime_module
    tables = make_tables()
    runtime = rt_mod.Runtime(
        database_url,
        tables=tables,
        user=("app_user", "user_id"),
        references={("main", "orders", "fk_orders_product"): "unknown_product"},
    )
    try:
        kinds = ["sold_out", "own_gone", "other", "value_error", "http", "sqlalchemy"]
        expected = {
            "sold_out": (409, "sold_out"),
            "own_gone": (410, "gone"),
            "other": (500, "internal_error"),
            "value_error": (500, "internal_error"),
            "http": (500, "internal_error"),
            "sqlalchemy": (500, "internal_error"),
        }
        logs = {}
        bodies = {}
        for kind in kinds:
            raise_it = _raiser(kind)

            def work(ctx, raise_it=raise_it):
                ctx.connection.execute(
                    ctx.tables["orders"].insert().values(user_id=1, product_id=1)
                )
                raise_it(ctx)

            route = rt_mod.Route(
                ROUTE_NAME,
                work,
                write=True,
                returns=pydantic.TypeAdapter(dict),
                refusals={"sold_out": 409, "gone": 410},
            )
            caplog.clear()
            caplog.set_level(logging.DEBUG, logger="dmt.api")
            resp = runtime.run(route, user=1)
            status = field(resp, "status_code")
            raw = field(resp, "body")
            if isinstance(raw, (bytes, bytearray)):
                raw = bytes(raw).decode("utf-8")
            bodies[kind] = raw
            assert (status, json.loads(raw)) == (
                expected[kind][0], {"error": expected[kind][1]}
            ), kind
            logs[kind] = [r for r in caplog.records if r.name == "dmt.api"]

        # The two refusals logged nothing.
        assert logs["sold_out"] == []
        assert logs["own_gone"] == []

        # "secret text" is logged at error level with the route's name, not answered.
        assert "secret text" not in bodies["value_error"]
        formatter = logging.Formatter("%(message)s")
        matching = []
        for record in logs["value_error"]:
            rendered = formatter.format(record)
            if "secret text" in rendered:
                matching.append((record, rendered))
        assert matching, "secret text not logged through dmt.api"
        assert any(
            rec.levelno == logging.ERROR and ROUTE_NAME in rendered
            for rec, rendered in matching
        )

        for kind in kinds:
            assert "secret text" not in bodies[kind]

        # orders is empty
        with runtime.engine.connect() as conn:
            count = conn.execute(text("SELECT count(*) FROM orders")).scalar()
        assert count == 0
    finally:
        runtime.engine.dispose()