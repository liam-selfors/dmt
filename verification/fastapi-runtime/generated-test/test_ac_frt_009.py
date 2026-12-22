# hotdocs-criterion: sha256:7b4d55efdfeabdd4c9baf2e8fcf1e13858e385818cb2f554607f1e88a73b5d01
import importlib.util
import sys
from typing import Optional

import pytest
import sqlalchemy as sa
from fastapi import Depends, FastAPI, Header
from fastapi.testclient import TestClient

import fastapi_runtime


SCHEMA = "s"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_database(path):
    url = "duckdb:///" + str(path)
    engine = sa.create_engine(url)
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE SCHEMA " + SCHEMA)
        conn.exec_driver_sql(
            "CREATE TABLE " + SCHEMA + ".app_user ("
            "user_id BIGINT PRIMARY KEY, handle VARCHAR(40))"
        )
        conn.exec_driver_sql(
            "INSERT INTO " + SCHEMA + ".app_user VALUES (1, 'ada'), (2, 'bo')"
        )
        conn.exec_driver_sql(
            "CREATE TABLE " + SCHEMA + ".product ("
            "product_id BIGINT PRIMARY KEY, "
            "slug VARCHAR(80) UNIQUE NOT NULL, "
            "stock INTEGER NOT NULL CHECK (stock >= 0))"
        )
        conn.exec_driver_sql(
            "INSERT INTO " + SCHEMA + ".product VALUES (1, 'atlas', 1), (2, 'blue', 5)"
        )
        conn.exec_driver_sql(
            "CREATE TABLE " + SCHEMA + ".orders ("
            "user_id BIGINT, product_id BIGINT, "
            "CONSTRAINT fk_orders_product FOREIGN KEY (product_id) "
            "REFERENCES " + SCHEMA + ".product (product_id), "
            "PRIMARY KEY (user_id, product_id))"
        )
    engine.dispose()
    return url


def make_tables():
    metadata = sa.MetaData(schema=SCHEMA)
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
        sa.Column("slug", sa.String(80), unique=True, nullable=False),
        sa.Column("stock", sa.Integer, nullable=False),
    )
    orders = sa.Table(
        "orders",
        metadata,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column(
            "product_id",
            sa.BigInteger,
            sa.ForeignKey(
                SCHEMA + ".product.product_id", name="fk_orders_product"
            ),
            primary_key=True,
        ),
    )
    return {"app_user": app_user, "product": product, "orders": orders}


@pytest.fixture
def runtime_module(tmp_path):
    source = fastapi_runtime.runtime_source()
    path = tmp_path / "runtime.py"
    path.write_text(source)
    return load_module(str(path), "runtime")


def make_runtime(module, url, current_user):
    return module.Runtime(
        url,
        tables=make_tables(),
        references={(SCHEMA, "orders", "fk_orders_product"): "unknown_product"},
        user=("app_user", "user_id"),
        current_user=current_user,
    )


def build_app(module, rt):
    app = FastAPI()
    module.install(app, max_body_bytes=1_000_000)

    @app.post("/signed")
    def signed(n: int, who=Depends(rt.signed_in)):
        return who

    @app.post("/anyone")
    def anyone(n: int, who=Depends(rt.anyone)):
        return who

    return app


def test_ac_frt_009_signed_in_and_anyone(runtime_module, tmp_path):
    url = make_database(tmp_path / "db.duckdb")

    def current_user(x_user: Optional[int] = Header(None)):
        return x_user

    rt = make_runtime(runtime_module, url, current_user)
    try:
        app = build_app(runtime_module, rt)
        with TestClient(app) as client:
            r = client.post("/signed", params={"n": "x"})
            assert r.status_code == 401, r.text
            assert field(r.json(), "error") == "not_signed_in"

            r = client.post("/signed", params={"n": "1"}, headers={"X-User": "0"})
            assert r.status_code == 200, r.text
            assert r.json() == 0

            r = client.post("/anyone", params={"n": "x"})
            assert r.status_code == 422, r.text

            r = client.post("/anyone", params={"n": "1"}, headers={"X-User": "0"})
            assert r.status_code == 200, r.text
            assert r.json() == 0
    finally:
        rt.engine.dispose()

    rt2 = make_runtime(runtime_module, url, None)
    try:
        app2 = build_app(runtime_module, rt2)
        with TestClient(app2) as client:
            r = client.post("/anyone", params={"n": "1"})
            assert r.status_code == 200, r.text
            assert r.json() is None
    finally:
        rt2.engine.dispose()