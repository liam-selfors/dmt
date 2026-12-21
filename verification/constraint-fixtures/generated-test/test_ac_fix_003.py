# hotdocs-criterion: sha256:a1d41bb9a811e601a3e92bc7460b8861361473bd2762f5be35d047205fe6497e
import importlib.util
import re
import sys
from decimal import Decimal
from pathlib import Path

import duckdb

import constraint_fixtures


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(constraint_fixtures.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


class RecordingConnection:
    adapter_type = "duckdb"

    def __init__(self, con):
        self._con = con
        self.events = []

    def execute(self, sql, params=None):
        self.events.append(("sql", sql, list(params) if params is not None else None))
        if params is None:
            self._con.execute(sql)
        else:
            self._con.execute(sql, list(params))

    def query(self, sql, params=None):
        self.events.append(("sql", sql, list(params) if params is not None else None))
        if params is None:
            cur = self._con.execute(sql)
        else:
            cur = self._con.execute(sql, list(params))
        if cur.description is None:
            return []
        cols = [d[0].lower() for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    def begin(self):
        self.events.append(("begin", None, None))
        self._con.begin()

    def rollback(self):
        self.events.append(("rollback", None, None))
        self._con.rollback()


def _make_database():
    con = duckdb.connect()
    con.execute("CREATE SCHEMA core")
    con.execute(
        "CREATE TABLE core.customer (id INTEGER PRIMARY KEY, email VARCHAR NOT NULL, "
        "CHECK (length(email) > 3))"
    )
    con.execute(
        "CREATE TABLE core.orders (id INTEGER PRIMARY KEY, customer_id INTEGER, "
        "amount DECIMAL(12,2))"
    )
    con.execute("BEGIN TRANSACTION")
    con.execute("INSERT INTO core.orders VALUES (50, 77, 1)")
    con.execute("COMMIT")
    return con


def _make_manifest():
    mt = _load_dependency("manifest-types")
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="email", type="string", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        checks=[mt.Check(name="ck_customer_email", expression="length(email) > 3")],
        original_file_path="models/shop.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="customer_id", type="integer"),
            mt.Column(name="amount", type="decimal(12,2)"),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
            )
        ],
        checks=[mt.Check(name="ck_orders_amount", expression="amount >= 0")],
        original_file_path="models/shop.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )


MODES = {
    "entity.shop.customer": {"pk_customer": "native", "ck_customer_email": "native"},
    "entity.shop.orders": {
        "pk_orders": "native",
        "fk_orders_customer": "test",
        "ck_orders_amount": "test",
    },
}


def _fixture(name, setup, unique_id, rows, expect, constraint=None):
    return constraint_fixtures.Fixture(
        name=name,
        path="fixtures/f.yml",
        description="",
        setup=list(setup),
        inserts=[{"unique_id": unique_id, "rows": rows}],
        expect=expect,
        constraint=constraint,
    )


def _make_fixtures():
    cust = "entity.shop.customer"
    orders = "entity.shop.orders"
    return [
        _fixture("one_customer", [], cust, [{"id": 1, "email": "a@b.c"}], "accepted"),
        _fixture(
            "orphan_order",
            ["one_customer"],
            orders,
            [{"id": 1, "customer_id": 99, "amount": 5}],
            "caught",
            "fk_orders_customer",
        ),
        _fixture(
            "negative_amount",
            ["one_customer"],
            orders,
            [{"id": 2, "customer_id": 1, "amount": -1}],
            "rejected",
        ),
        _fixture("short_email", [], cust, [{"id": 2, "email": "x"}], "rejected"),
        _fixture(
            "good_order",
            ["one_customer"],
            orders,
            [{"id": 3, "customer_id": 1, "amount": 10}],
            "accepted",
        ),
        _fixture(
            "bad_setup",
            ["short_email"],
            orders,
            [{"id": 4, "customer_id": 2, "amount": 1}],
            "caught",
        ),
        _fixture(
            "email_twice",
            ["one_customer", "orphan_order"],
            cust,
            [{"id": 1, "email": "d@e.f"}],
            "caught",
        ),
    ]


def _is_insert(event):
    return event[0] == "sql" and event[1].lstrip().upper().startswith("INSERT")


def _mentions(event, text):
    if text in event[1]:
        return True
    return any(isinstance(p, str) and p == text for p in (event[2] or []))


def _is_orders_insert(event):
    return _is_insert(event) and re.search(
        r"insert\s+into\s+[^\s(]*orders", event[1].lower()
    ) is not None


def _results_names(run):
    return [field(r, "name") for r in field(run, "results")]


def test_ac_fix_003_runs_in_order_rolls_back_and_expands_setup():
    dc = _load_dependency("dialect-core")
    con = _make_database()
    manifest = _make_manifest()
    fixtures = _make_fixtures()
    conn = RecordingConnection(con)

    run = constraint_fixtures.run_fixtures(
        fixtures, manifest, MODES, conn, dc.BaseDialect()
    )

    assert _results_names(run) == [
        "one_customer",
        "orphan_order",
        "negative_amount",
        "short_email",
        "good_order",
        "bad_setup",
        "email_twice",
    ]

    assert con.execute("SELECT COUNT(*) FROM core.customer").fetchone()[0] == 0
    order_rows = con.execute(
        "SELECT id, customer_id, amount FROM core.orders ORDER BY id"
    ).fetchall()
    assert len(order_rows) == 1
    assert order_rows[0][0] == 50
    assert order_rows[0][1] == 77
    assert Decimal(str(order_rows[0][2])) == Decimal("1")

    # The events of the last fixture (email_twice): from the last begin on.
    begin_indexes = [i for i, e in enumerate(conn.events) if e[0] == "begin"]
    assert begin_indexes, "connection.begin() was never called"
    segment = conn.events[begin_indexes[-1]:]

    one_customer_inserts = [
        i for i, e in enumerate(segment) if _is_insert(e) and _mentions(e, "a@b.c")
    ]
    assert len(one_customer_inserts) == 1, segment
    orphan_inserts = [i for i, e in enumerate(segment) if _is_orders_insert(e)]
    assert orphan_inserts, segment
    assert one_customer_inserts[0] < orphan_inserts[0]


def test_ac_fix_003_select_skips_other_entities():
    dc = _load_dependency("dialect-core")
    con = _make_database()
    manifest = _make_manifest()
    fixtures = _make_fixtures()

    first = RecordingConnection(con)
    constraint_fixtures.run_fixtures(fixtures, manifest, MODES, first, dc.BaseDialect())

    conn = RecordingConnection(con)
    run = constraint_fixtures.run_fixtures(
        fixtures,
        manifest,
        MODES,
        conn,
        dc.BaseDialect(),
        select=["entity.shop.customer"],
    )

    assert _results_names(run) == ["one_customer", "short_email", "email_twice"]