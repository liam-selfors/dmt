# hotdocs-criterion: sha256:9faf4adc3e19c79564a97eb9a9322992c65d2a06887b6954bf067cb097ecdeee
import importlib.util
import json
import sys
from datetime import datetime, timezone

import pytest
import pydantic
import sqlalchemy as sa

import fastapi_runtime


SCHEMA = "frt011"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def runtime_module(tmp_path):
    source = fastapi_runtime.runtime_source()
    module_dir = tmp_path / "runtime_mod"
    module_dir.mkdir()
    path = module_dir / "runtime.py"
    path.write_text(source, encoding="utf-8")
    return load_module(str(path), "dmt_ac_frt_011_runtime")


def make_test_database(db_path):
    engine = sa.create_engine("duckdb:///" + str(db_path))
    try:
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
    finally:
        engine.dispose()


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
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
        sa.Column("stock", sa.Integer, nullable=False),
    )
    orders = sa.Table(
        "orders",
        metadata,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column(
            "product_id",
            sa.BigInteger,
            sa.ForeignKey(SCHEMA + ".product.product_id", name="fk_orders_product"),
            primary_key=True,
        ),
    )
    return {"app_user": app_user, "product": product, "orders": orders}


def test_configuration_errors_and_postgres_driver(runtime_module, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = runtime_module
    pg_url = "postgresql://nobody@localhost:1/none"

    with pytest.raises(rt.ConfigurationError):
        rt.Runtime("sqlite:///x.db", tables={})

    with pytest.raises(rt.ConfigurationError) as excinfo:
        rt.Runtime("mysql://bob@dbhost.example/d", tables={})
    text = str(excinfo.value)
    assert "bob" not in text
    assert "dbhost" not in text
    assert "mysql" in text.lower()

    with pytest.raises(rt.ConfigurationError):
        rt.Runtime(pg_url, tables={}, lock_timeout=0)

    with pytest.raises(rt.ConfigurationError):
        rt.Runtime(pg_url, tables={}, time_zone="Mars/Base")

    runtime = rt.Runtime(pg_url, tables={})
    try:
        engine = field(runtime, "engine")
        assert engine.dialect.driver == "psycopg"
    finally:
        field(runtime, "engine").dispose()


def test_clock_time_zone_and_settings_on_duckdb(runtime_module, tmp_path):
    rt = runtime_module
    db_path = tmp_path / "db.duckdb"
    make_test_database(db_path)
    url = "duckdb:///" + str(db_path)
    tables = make_tables()
    references = {(SCHEMA, "orders", "fk_orders_product"): "unknown_product"}

    settings = object()
    seen = {}

    def work(ctx):
        seen["settings"] = field(ctx, "settings")
        return {
            "now": ctx.now().isoformat(),
            "today": ctx.today().isoformat(),
        }

    route = rt.Route(
        name="clock",
        work=work,
        access="anyone",
        returns=pydantic.TypeAdapter(dict),
    )

    runtime = rt.Runtime(
        url,
        tables=tables,
        references=references,
        user=("app_user", "user_id"),
        settings=settings,
        clock=lambda: datetime(2026, 3, 1, 2, 30, tzinfo=timezone.utc),
        time_zone="America/New_York",
    )
    try:
        response = runtime.run(route)
        assert field(response, "status_code") == 200
        body = json.loads(field(response, "body"))
        assert body["now"] == "2026-02-28T21:30:00-05:00"
        assert body["today"] == "2026-02-28"
        assert seen["settings"] is settings
    finally:
        field(runtime, "engine").dispose()

    naive_seen = {}

    def naive_work(ctx):
        try:
            ctx.now()
        except ValueError:
            naive_seen["raised"] = True
        else:
            naive_seen["raised"] = False
        return {}

    naive_route = rt.Route(
        name="naive",
        work=naive_work,
        access="anyone",
        returns=pydantic.TypeAdapter(dict),
    )

    naive_runtime = rt.Runtime(
        url,
        tables=tables,
        references=references,
        user=("app_user", "user_id"),
        clock=lambda: datetime(2026, 3, 1, 2, 30),
        time_zone="America/New_York",
    )
    try:
        naive_runtime.run(naive_route)
        assert naive_seen.get("raised") is True
    finally:
        field(naive_runtime, "engine").dispose()