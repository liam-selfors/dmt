# hotdocs-criterion: sha256:e45de8735ba5f76bfc79f911adee8443a6dd3d9a3039ff583e316fe96845229b
import importlib.util
import json
import os
import sys
import threading
import time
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


def _candidate_urls():
    urls = []
    for name in (
        "DMT_TEST_POSTGRES_URL",
        "DMT_POSTGRES_URL",
        "TEST_POSTGRES_URL",
        "POSTGRES_URL",
        "POSTGRESQL_URL",
        "PG_URL",
        "DATABASE_URL",
    ):
        value = os.environ.get(name)
        if value and value.startswith("postgres"):
            if value.startswith("postgres://"):
                value = "postgresql://" + value[len("postgres://"):]
            if value.startswith("postgresql://"):
                value = "postgresql+psycopg://" + value[len("postgresql://"):]
            urls.append(value)
    if importlib.util.find_spec("psycopg") is not None:
        urls.append("postgresql+psycopg://localhost/postgres")
        urls.append("postgresql+psycopg://postgres@localhost/postgres")
    return urls


def _postgres_engine():
    for url in _candidate_urls():
        engine = None
        try:
            engine = sa.create_engine(url)
            with engine.connect() as conn:
                conn.exec_driver_sql("SELECT 1")
            return engine
        except Exception:
            if engine is not None:
                try:
                    engine.dispose()
                except Exception:
                    pass
    pytest.skip("no reachable PostgreSQL database")


def answer(response):
    status = field(response, "status_code")
    body = field(response, "body")
    if isinstance(body, (bytes, bytearray)):
        body = body.decode("utf-8")
    data = json.loads(body) if body else None
    error = data.get("error") if isinstance(data, dict) else None
    return status, error, data


def settings_work(ctx):
    conn = field(ctx, "connection")
    row = conn.exec_driver_sql(
        "SELECT current_setting('transaction_isolation'), "
        "current_setting('transaction_read_only'), "
        "current_setting('lock_timeout')"
    ).one()
    return {
        "transaction_isolation": row[0],
        "transaction_read_only": row[1],
        "lock_timeout": row[2],
    }


@pytest.fixture
def pg(tmp_path):
    setup = _postgres_engine()
    schema = "frt_" + uuid.uuid4().hex[:12]
    with setup.begin() as conn:
        conn.exec_driver_sql("CREATE SCHEMA " + schema)
        conn.exec_driver_sql(
            "CREATE TABLE " + schema + ".app_user ("
            "user_id bigint PRIMARY KEY, handle varchar(40))"
        )
        conn.exec_driver_sql(
            "CREATE TABLE " + schema + ".product ("
            "product_id bigint PRIMARY KEY, "
            "slug varchar(80) UNIQUE NOT NULL, "
            "stock integer NOT NULL CHECK (stock >= 0))"
        )
        conn.exec_driver_sql(
            "CREATE TABLE " + schema + ".orders ("
            "user_id bigint, product_id bigint, "
            "CONSTRAINT fk_orders_product FOREIGN KEY (product_id) "
            "REFERENCES " + schema + ".product (product_id), "
            "PRIMARY KEY (user_id, product_id))"
        )
        conn.exec_driver_sql(
            "INSERT INTO " + schema + ".app_user VALUES (1, 'ada'), (2, 'bo')"
        )
        conn.exec_driver_sql(
            "INSERT INTO " + schema + ".product VALUES (1, 'atlas', 1), (2, 'blue', 5)"
        )
    with setup.connect() as conn:
        default_lock_timeout = conn.exec_driver_sql(
            "SELECT current_setting('lock_timeout')"
        ).scalar()

    metadata = sa.MetaData()
    tables = {
        name: sa.Table(name, metadata, schema=schema, autoload_with=setup)
        for name in ("app_user", "product", "orders")
    }

    path = tmp_path / "runtime.py"
    path.write_text(fastapi_runtime.runtime_source())
    runtime_module = load_module(str(path), "runtime")

    runtime = runtime_module.Runtime(
        setup.url.render_as_string(hide_password=False),
        tables=tables,
        references={(schema, "orders", "fk_orders_product"): "unknown_product"},
        user=("app_user", "user_id"),
        lock_timeout=0.5,
        engine_options={"pool_size": 1, "max_overflow": 0},
    )
    holder_engine = sa.create_engine(setup.url)
    state = {
        "module": runtime_module,
        "runtime": runtime,
        "schema": schema,
        "setup": setup,
        "holder": holder_engine,
        "default_lock_timeout": default_lock_timeout,
    }
    try:
        yield state
    finally:
        try:
            field(runtime, "engine").dispose()
        except Exception:
            pass
        holder_engine.dispose()
        with setup.begin() as conn:
            conn.exec_driver_sql("DROP SCHEMA " + schema + " CASCADE")
        setup.dispose()


def test_ac_frt_004_postgres_isolation_lock_timeout_and_table_lock(pg):
    rt_module = pg["module"]
    runtime = pg["runtime"]
    schema = pg["schema"]
    returns = pydantic.TypeAdapter(dict)

    read_route = rt_module.Route("read_settings", settings_work, returns=returns)
    write_route = rt_module.Route(
        "write_settings", settings_work, write=True, returns=returns
    )
    lock_route = rt_module.Route(
        "lock_settings", settings_work, write=True, lock="orders", returns=returns
    )

    results = []
    for route in (read_route, write_route, lock_route, read_route):
        status, error, data = answer(runtime.run(route, user=1))
        assert status == 200, (status, error, data)
        results.append(data)

    assert results[0]["transaction_isolation"] == "repeatable read"
    assert results[0]["transaction_read_only"] == "on"

    assert results[1]["transaction_isolation"] == "serializable"
    assert results[1]["transaction_read_only"] == "off"
    assert results[1]["lock_timeout"] == "500ms"

    assert results[2]["transaction_isolation"] == "read committed"
    assert results[2]["transaction_read_only"] == "off"
    assert results[2]["lock_timeout"] == "500ms"

    assert results[3]["transaction_isolation"] == "repeatable read"
    assert results[3]["lock_timeout"] == pg["default_lock_timeout"]

    # A held SHARE ROW EXCLUSIVE lock makes the locked route answer 503 busy.
    calls = []

    def locked_work(ctx):
        calls.append(1)
        return {"ok": True}

    locked_route = rt_module.Route(
        "locked", locked_work, write=True, lock="orders", returns=returns
    )
    holder = pg["holder"].connect()
    try:
        transaction = holder.begin()
        holder.exec_driver_sql(
            "LOCK TABLE " + schema + ".orders IN SHARE ROW EXCLUSIVE MODE"
        )
        started = time.monotonic()
        status, error, data = answer(runtime.run(locked_route, user=1))
        elapsed = time.monotonic() - started
        assert status == 503, (status, error, data)
        assert error == "busy"
        assert elapsed < 5.0
        assert calls == []
        transaction.rollback()
    finally:
        holder.close()

    status, error, data = answer(runtime.run(locked_route, user=1))
    assert status == 200, (status, error, data)
    assert calls == [1]

    # Ten concurrent buyers of the single "atlas": one 200, nine 409.
    with pg["setup"].begin() as conn:
        for user_id in range(3, 11):
            conn.exec_driver_sql(
                "INSERT INTO " + schema + ".app_user VALUES ("
                + repr(user_id) + ", " + repr("user" + str(user_id)) + ")"
            )

    def buy_work(ctx):
        conn = field(ctx, "connection")
        orders = field(ctx, "tables")["orders"]
        count = conn.execute(
            sa.select(sa.func.count()).select_from(orders).where(
                orders.c.product_id == 1
            )
        ).scalar()
        if count >= 1:
            raise field(ctx, "refuse")("sold_out")
        user_row = field(ctx, "user")
        conn.execute(
            orders.insert().values(user_id=user_row["user_id"], product_id=1)
        )
        return {"ok": True}

    buy_route = rt_module.Route(
        "buy",
        buy_work,
        write=True,
        lock="orders",
        returns=returns,
        refusals={"sold_out": 409},
    )

    outcomes = []
    outcomes_lock = threading.Lock()

    def buyer(user_id):
        try:
            status, error, _ = answer(runtime.run(buy_route, user=user_id))
            outcome = (status, error)
        except Exception as exc:  # pragma: no cover - reported below
            outcome = ("exception", repr(exc))
        with outcomes_lock:
            outcomes.append(outcome)

    threads = [threading.Thread(target=buyer, args=(u,)) for u in range(1, 11)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    assert all(not t.is_alive() for t in threads)

    statuses = sorted(o[0] for o in outcomes if isinstance(o[0], int))
    assert len(outcomes) == 10, outcomes
    assert statuses.count(200) == 1, outcomes
    assert statuses.count(409) == 9, outcomes
    assert all(o[1] == "sold_out" for o in outcomes if o[0] == 409), outcomes

    with pg["setup"].connect() as conn:
        assert conn.exec_driver_sql(
            "SELECT count(*) FROM " + schema + ".orders WHERE product_id = 1"
        ).scalar() == 1