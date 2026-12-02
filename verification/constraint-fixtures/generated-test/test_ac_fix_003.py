# hotdocs-criterion: sha256:10b1d344f7da4d0ac3dbdfc8b32fe97fb494ee1fadd8353a9b353d16dc754624
import importlib.util
import os
import sys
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


class RecordingConnection:
    adapter_type = "duckdb"

    def __init__(self, raw):
        self.raw = raw
        self.log = []

    def execute(self, sql, params=None):
        self.log.append(("SQL", sql, list(params) if params is not None else None))
        if params is None:
            self.raw.execute(sql)
        else:
            self.raw.execute(sql, params)

    def query(self, sql, params=None):
        self.log.append(("SQL", sql, list(params) if params is not None else None))
        if params is None:
            cur = self.raw.execute(sql)
        else:
            cur = self.raw.execute(sql, params)
        if cur.description is None:
            return []
        cols = [d[0].lower() for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    def begin(self):
        self.log.append(("BEGIN", None, None))
        self.raw.begin()

    def rollback(self):
        self.log.append(("ROLLBACK", None, None))
        self.raw.rollback()


def _make_db():
    raw = duckdb.connect()
    raw.execute("CREATE SCHEMA core")
    raw.execute(
        "CREATE TABLE core.customer (id INTEGER PRIMARY KEY, email VARCHAR NOT NULL, "
        "CHECK (length(email) > 3))"
    )
    raw.execute(
        "CREATE TABLE core.orders (id INTEGER PRIMARY KEY, customer_id INTEGER, "
        "amount DECIMAL(12,2))"
    )
    raw.execute("BEGIN")
    raw.execute("INSERT INTO core.orders VALUES (50, 77, 1)")
    raw.execute("COMMIT")
    return raw


def _make_manifest():
    mt = _load_dep("manifest-types")
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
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


def _fx(name, setup, uid, rows, expect, constraint=None):
    return constraint_fixtures.Fixture(
        name=name,
        path="fixtures/f.yml",
        description="",
        setup=setup,
        inserts=[{"unique_id": uid, "rows": rows}],
        expect=expect,
        constraint=constraint,
    )


def _make_fixtures():
    cu = "entity.shop.customer"
    od = "entity.shop.orders"
    return [
        _fx("one_customer", [], cu, [{"id": 1, "email": "a@b.c"}], "accepted"),
        _fx("orphan_order", ["one_customer"], od,
            [{"id": 1, "customer_id": 99, "amount": 5}], "caught", "fk_orders_customer"),
        _fx("negative_amount", ["one_customer"], od,
            [{"id": 2, "customer_id": 1, "amount": -1}], "rejected"),
        _fx("short_email", [], cu, [{"id": 2, "email": "x"}], "rejected"),
        _fx("good_order", ["one_customer"], od,
            [{"id": 3, "customer_id": 1, "amount": 10}], "accepted"),
        _fx("bad_setup", ["short_email"], od,
            [{"id": 4, "customer_id": 2, "amount": 1}], "caught"),
        _fx("email_twice", ["one_customer", "orphan_order"], cu,
            [{"id": 1, "email": "d@e.f"}], "caught"),
    ]


def _dialect():
    dc = _load_dep("dialect-core")
    return dc.BaseDialect()


def _names(run):
    return [field(r, "name") for r in field(run, "results")]


def _norm(sql):
    return " ".join(sql.replace('"', "").lower().split())


def _mentions(entry, needle):
    _, sql, params = entry
    if needle in sql:
        return True
    return any(p == needle or str(p) == needle for p in (params or []))


def test_run_fixtures_order_cleanup_and_setup_expansion():
    raw = _make_db()
    manifest = _make_manifest()
    fixtures = _make_fixtures()
    conn = RecordingConnection(raw)

    run = constraint_fixtures.run_fixtures(fixtures, manifest, MODES, conn, _dialect())

    assert _names(run) == [
        "one_customer", "orphan_order", "negative_amount", "short_email",
        "good_order", "bad_setup", "email_twice",
    ]

    assert raw.execute("SELECT COUNT(*) FROM core.customer").fetchone()[0] == 0
    order_rows = raw.execute("SELECT id, customer_id, amount FROM core.orders").fetchall()
    assert len(order_rows) == 1
    assert tuple(order_rows[0]) == (50, 77, 1)

    begin_idx = [i for i, e in enumerate(conn.log) if e[0] == "BEGIN"]
    assert len(begin_idx) == 7
    segment = conn.log[begin_idx[6]:]
    inserts = [e for e in segment if e[0] == "SQL" and _norm(e[1]).startswith("insert")]

    one_customer_ins = [
        i for i, e in enumerate(inserts)
        if "core.customer" in _norm(e[1]) and _mentions(e, "a@b.c")
    ]
    assert len(one_customer_ins) == 1
    orphan_ins = [
        i for i, e in enumerate(inserts)
        if "core.orders" in _norm(e[1]) and _mentions(e, "99")
    ]
    assert len(orphan_ins) >= 1
    assert one_customer_ins[0] < orphan_ins[0]


def test_run_fixtures_select_skips_other_entities():
    raw = _make_db()
    manifest = _make_manifest()
    fixtures = _make_fixtures()
    conn = RecordingConnection(raw)

    run = constraint_fixtures.run_fixtures(
        fixtures, manifest, MODES, conn, _dialect(), select=["entity.shop.customer"]
    )

    assert _names(run) == ["one_customer", "short_email", "email_twice"]