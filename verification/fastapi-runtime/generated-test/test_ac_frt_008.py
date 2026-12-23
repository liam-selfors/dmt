# hotdocs-criterion: sha256:161ea8360b9224918d8e7d40ca13e1d81519647f4d855b4a4bf9acfd9e78dcfd
"""AC-FRT-008: DuckDB constraint errors are answered by exception class and message."""

import importlib.util
import json
import sys

import pydantic
import pytest
import sqlalchemy as sa

import fastapi_runtime


SCHEMA = "app"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_runtime(tmp_path):
    path = tmp_path / "runtime.py"
    path.write_text(fastapi_runtime.runtime_source())
    return load_module(str(path), "runtime_ac_frt_008")


def make_tables():
    metadata = sa.MetaData()
    app_user = sa.Table(
        "app_user",
        metadata,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column("handle", sa.String(40)),
        schema=SCHEMA,
    )
    product = sa.Table(
        "product",
        metadata,
        sa.Column("product_id", sa.BigInteger, primary_key=True),
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
        sa.Column("stock", sa.Integer, nullable=False),
        schema=SCHEMA,
    )
    orders = sa.Table(
        "orders",
        metadata,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column("product_id", sa.BigInteger, primary_key=True),
        schema=SCHEMA,
    )
    return {"app_user": app_user, "product": product, "orders": orders}


def create_database(url):
    engine = sa.create_engine(url)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("create schema " + SCHEMA)
            conn.exec_driver_sql(
                "create table " + SCHEMA + ".app_user ("
                "user_id bigint primary key, "
                "handle varchar(40))"
            )
            conn.exec_driver_sql(
                "create table " + SCHEMA + ".product ("
                "product_id bigint primary key, "
                "slug varchar(80) unique not null, "
                "stock integer not null check (stock >= 0))"
            )
            conn.exec_driver_sql(
                "create table " + SCHEMA + ".orders ("
                "user_id bigint, "
                "product_id bigint, "
                "constraint fk_orders_product foreign key (product_id) "
                "references " + SCHEMA + ".product (product_id), "
                "primary key (user_id, product_id))"
            )
            conn.exec_driver_sql(
                "insert into " + SCHEMA + ".app_user values (1, 'ada'), (2, 'bo')"
            )
            conn.exec_driver_sql(
                "insert into " + SCHEMA + ".product values (1, 'atlas', 1), (2, 'blue', 5)"
            )
            # Product 1 has an order, so deleting it is refused as in use.
            conn.exec_driver_sql("insert into " + SCHEMA + ".orders values (1, 1)")
    finally:
        engine.dispose()


def snapshot(url):
    engine = sa.create_engine(url)
    try:
        with engine.connect() as conn:
            result = {}
            for name, order in (
                ("app_user", "user_id"),
                ("product", "product_id"),
                ("orders", "user_id, product_id"),
            ):
                rows = conn.exec_driver_sql(
                    "select * from " + SCHEMA + "." + name + " order by " + order
                ).fetchall()
                result[name] = [tuple(row) for row in rows]
            return result
    finally:
        engine.dispose()


def answer(response):
    status = field(response, "status_code")
    body = field(response, "body")
    if isinstance(body, (bytes, bytearray)):
        body = body.decode("utf-8")
    data = json.loads(body) if isinstance(body, str) else body
    error = field(data, "error")
    if isinstance(error, dict):
        error = error.get("code", error)
    return status, error


def test_duckdb_constraint_errors_are_answered_by_class_and_message(tmp_path):
    runtime_module = load_runtime(tmp_path)
    db_path = tmp_path / "db.duckdb"
    url = "duckdb:///" + str(db_path)
    create_database(url)
    before = snapshot(url)

    tables = make_tables()

    def insert_user_again(ctx):
        t = field(ctx, "tables")["app_user"]
        field(ctx, "connection").execute(sa.insert(t).values(user_id=1, handle="again"))
        return {}

    def insert_unknown_product_order(ctx):
        t = field(ctx, "tables")["orders"]
        field(ctx, "connection").execute(sa.insert(t).values(user_id=1, product_id=99))
        return {}

    def delete_ordered_product(ctx):
        t = field(ctx, "tables")["product"]
        field(ctx, "connection").execute(sa.delete(t).where(t.c.product_id == 1))
        return {}

    def insert_null_slug(ctx):
        t = field(ctx, "tables")["product"]
        field(ctx, "connection").execute(
            sa.insert(t).values(product_id=3, slug=None, stock=1)
        )
        return {}

    def set_negative_stock(ctx):
        t = field(ctx, "tables")["product"]
        field(ctx, "connection").execute(
            sa.update(t).where(t.c.product_id == 2).values(stock=-1)
        )
        return {}

    def set_huge_stock(ctx):
        t = field(ctx, "tables")["product"]
        field(ctx, "connection").execute(
            sa.update(t).where(t.c.product_id == 2).values(stock=2 ** 40)
        )
        return {}

    returns = pydantic.TypeAdapter(dict)
    cases = [
        ("insert_user_again", insert_user_again, (409, "conflict")),
        ("insert_unknown_product_order", insert_unknown_product_order, (422, "unknown_reference")),
        ("delete_ordered_product", delete_ordered_product, (409, "in_use")),
        ("insert_null_slug", insert_null_slug, (422, "check_failed")),
        ("set_negative_stock", set_negative_stock, (422, "check_failed")),
        ("set_huge_stock", set_huge_stock, (422, "invalid_field")),
    ]

    runtime = runtime_module.Runtime(
        url,
        tables=tables,
        references={(SCHEMA, "orders", "fk_orders_product"): "unknown_product"},
        user=("app_user", "user_id"),
    )
    answers = {}
    try:
        for name, work, _expected in cases:
            route = runtime_module.Route(name, work, write=True, returns=returns)
            response = runtime.run(route, user=1)
            answers[name] = answer(response)
    finally:
        runtime.engine.dispose()

    expected = {name: exp for name, _work, exp in cases}
    assert answers == expected

    after = snapshot(url)
    assert after == before