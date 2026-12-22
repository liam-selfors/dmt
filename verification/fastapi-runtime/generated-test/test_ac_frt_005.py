# hotdocs-criterion: sha256:052b2c4bc5abfbeccdf2968c98b4579442594ef7dad2112f309217ae0e544a53
import importlib.util
import json
import sys
import threading
import time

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


DDL = [
    "CREATE TABLE app_user (user_id BIGINT PRIMARY KEY, handle VARCHAR(40))",
    "CREATE TABLE product (product_id BIGINT PRIMARY KEY, "
    "slug VARCHAR(80) UNIQUE NOT NULL, "
    "stock INTEGER NOT NULL CHECK (stock >= 0))",
    "CREATE TABLE orders (user_id BIGINT, product_id BIGINT, "
    "PRIMARY KEY (user_id, product_id), "
    "CONSTRAINT fk_orders_product FOREIGN KEY (product_id) "
    "REFERENCES product (product_id))",
    "INSERT INTO app_user VALUES (1, 'ada'), (2, 'bo')",
    "INSERT INTO product VALUES (1, 'atlas', 1), (2, 'blue', 5)",
]


def make_tables():
    md = sa.MetaData()
    app_user = sa.Table(
        "app_user",
        md,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column("handle", sa.String(40)),
    )
    product = sa.Table(
        "product",
        md,
        sa.Column("product_id", sa.BigInteger, primary_key=True),
        sa.Column("slug", sa.String(80), unique=True, nullable=False),
        sa.Column("stock", sa.Integer, nullable=False),
    )
    orders = sa.Table(
        "orders",
        md,
        sa.Column("user_id", sa.BigInteger, primary_key=True),
        sa.Column(
            "product_id",
            sa.BigInteger,
            sa.ForeignKey("product.product_id", name="fk_orders_product"),
            primary_key=True,
        ),
    )
    return {"app_user": app_user, "product": product, "orders": orders}


@pytest.fixture
def runtime_module(tmp_path):
    source = fastapi_runtime.runtime_source()
    mod_dir = tmp_path / "rt_mod"
    mod_dir.mkdir()
    path = mod_dir / "runtime.py"
    path.write_text(source, encoding="utf-8")
    return load_module(str(path), "frt_runtime_ac_frt_005")


@pytest.fixture
def db_url(tmp_path):
    path = tmp_path / "db.duckdb"
    url = "duckdb:///" + str(path)
    engine = sa.create_engine(url)
    with engine.begin() as conn:
        for stmt in DDL:
            conn.exec_driver_sql(stmt)
    engine.dispose()
    return url


def make_runtime(rt, url, lock_timeout):
    return rt.Runtime(
        url,
        tables=make_tables(),
        references={("main", "orders", "fk_orders_product"): "unknown_product"},
        user=("app_user", "user_id"),
        lock_timeout=lock_timeout,
    )


def status_of(resp):
    if isinstance(resp, dict):
        return resp["status"]
    s = getattr(resp, "status_code", None)
    if s is None:
        s = getattr(resp, "status")
    return s


def error_of(resp):
    if isinstance(resp, dict):
        body = resp.get("body")
    else:
        body = getattr(resp, "body", None)
    if body is None:
        return None
    if isinstance(body, (bytes, bytearray)):
        body = body.decode("utf-8")
    if isinstance(body, str):
        if not body.strip():
            return None
        try:
            body = json.loads(body)
        except ValueError:
            return None
    if isinstance(body, dict):
        return body.get("error")
    return None


def answer(resp):
    return status_of(resp), error_of(resp)


def test_lock_busy_and_other_routes(runtime_module, db_url):
    rt = runtime_module
    runtime = make_runtime(rt, db_url, 0.3)
    try:
        started = threading.Event()
        release = threading.Event()
        calls_guard = threading.Lock()
        calls = {"orders": 0}

        def orders_work(ctx):
            with calls_guard:
                calls["orders"] += 1
                n = calls["orders"]
            conn = field(ctx, "connection")
            orders = field(ctx, "tables")["orders"]
            conn.execute(sa.select(sa.func.count()).select_from(orders)).scalar()
            if n == 1:
                started.set()
                release.wait(10)
            return {"n": n}

        def product_work(ctx):
            conn = field(ctx, "connection")
            product = field(ctx, "tables")["product"]
            rows = conn.execute(sa.select(product.c.product_id)).fetchall()
            return {"count": len(rows)}

        def plain_work(ctx):
            conn = field(ctx, "connection")
            product = field(ctx, "tables")["product"]
            rows = conn.execute(sa.select(product.c.product_id)).fetchall()
            return {"count": len(rows)}

        adapter = pydantic.TypeAdapter(dict)
        orders_route = rt.Route(
            "lock_orders", orders_work, write=True, lock="orders", returns=adapter
        )
        product_route = rt.Route(
            "lock_product", product_work, write=True, lock="product", returns=adapter
        )
        plain_route = rt.Route("plain", plain_work, returns=adapter)

        first = {}

        def first_run():
            try:
                first["resp"] = runtime.run(orders_route, user=1)
            except BaseException as exc:  # pragma: no cover - reported below
                first["exc"] = exc

        t = threading.Thread(target=first_run)
        t.start()
        try:
            assert started.wait(10), "first run never reached work"

            second = runtime.run(orders_route, user=1)
            assert answer(second) == (503, "busy")
            with calls_guard:
                assert calls["orders"] == 1

            other_product = runtime.run(product_route, user=1)
            assert status_of(other_product) == 200
            other_plain = runtime.run(plain_route, user=1)
            assert status_of(other_plain) == 200
        finally:
            release.set()
            t.join(20)

        assert not t.is_alive()
        assert "exc" not in first, repr(first.get("exc"))
        assert status_of(first["resp"]) == 200

        again = runtime.run(orders_route, user=1)
        assert status_of(again) == 200
        with calls_guard:
            assert calls["orders"] == 2
    finally:
        runtime.engine.dispose()


def test_eight_threads_serialize_stock_decrement(runtime_module, db_url):
    rt = runtime_module
    # Same runtime shape as above; a roomier lock_timeout keeps the eight
    # serialized transactions from being refused 503 on a slow machine.
    runtime = make_runtime(rt, db_url, 5.0)
    try:

        def buy_work(ctx):
            conn = field(ctx, "connection")
            product = field(ctx, "tables")["product"]
            stock = conn.execute(
                sa.select(product.c.stock).where(product.c.product_id == 2)
            ).scalar_one()
            if stock == 0:
                raise field(ctx, "refuse")("sold_out")
            time.sleep(0.02)
            conn.execute(
                sa.update(product)
                .where(product.c.product_id == 2)
                .values(stock=stock - 1)
            )
            return {"stock": stock - 1}

        route = rt.Route(
            "buy",
            buy_work,
            write=True,
            lock="product",
            returns=pydantic.TypeAdapter(dict),
            refusals={"sold_out": 409},
        )

        barrier = threading.Barrier(8)
        results = [None] * 8
        errors = []

        def worker(i):
            try:
                barrier.wait(10)
                results[i] = runtime.run(route, user=1)
            except BaseException as exc:  # pragma: no cover - reported below
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(60)
        assert not any(th.is_alive() for th in threads)
        assert errors == []

        answers = [answer(r) for r in results]
        ok = [a for a in answers if a[0] == 200]
        refused = [a for a in answers if a[1] == "sold_out"]
        assert len(ok) == 5, answers
        assert len(refused) == 3, answers
        assert all(a[0] == 409 for a in refused), answers

        with runtime.engine.connect() as conn:
            stock = conn.exec_driver_sql(
                "SELECT stock FROM product WHERE product_id = 2"
            ).scalar()
        assert stock == 0
    finally:
        runtime.engine.dispose()