# hotdocs-criterion: sha256:b32c535618a295ddad90f333739bd6d48c09135a910b202877003fc7b9eb76ba
import copy
import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    for p in Path(migration_planner.__file__).resolve().parents:
        if p.name == "gen":
            return p
    cand = Path.cwd() / "gen"
    if cand.is_dir():
        return cand
    raise RuntimeError("no gen directory found")


def _load_dep(slug):
    name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (name + ".py")
    path = flat if flat.is_file() else base / name / "__init__.py"
    existing = sys.modules.get(name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), name)


_CACHE = {}


def _deps():
    if "mt" not in _CACHE:
        _CACHE["mt"] = _load_dep("manifest-types")
        _CACHE["dc"] = _load_dep("dialect-core")
    return _CACHE["mt"], _CACHE["dc"]


def _pg_class():
    if "Pg" in _CACHE:
        return _CACHE["Pg"]
    _, dc = _deps()
    BaseDialect = dc.BaseDialect
    shared = BaseDialect.__dict__.get("capabilities", None)
    if not dataclasses.is_dataclass(shared):
        shared = getattr(BaseDialect, "capabilities", None)
    if not dataclasses.is_dataclass(shared):
        shared = BaseDialect().capabilities
    caps = dataclasses.replace(shared, dialect="postgres", indexes=True)

    class Pg(BaseDialect):
        name = "postgres"
        variant = None

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.capabilities = caps

        def fold_identifier(self, name):
            return name.lower()

        def create_extension(self, name, schema):
            return ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")]

        def create_index(self, n, i):
            pg = field(i, "postgres")
            opclasses = []
            if pg:
                opclasses = (pg["opclass"] if isinstance(pg, dict) else getattr(pg, "opclass")) or []
            cols = []
            for idx, c in enumerate(field(i, "columns")):
                text = self.quote_identifier(c)
                if idx < len(opclasses) and opclasses[idx]:
                    text += " " + opclasses[idx]
                cols.append(text)
            unique = "UNIQUE " if field(i, "unique") else ""
            return [
                "CREATE " + unique + "INDEX " + self.quote_identifier(field(i, "name"))
                + " ON " + self.relation(n) + " (" + ", ".join(cols) + ")"
            ]

    Pg.capabilities = caps
    _CACHE["Pg"] = Pg
    return Pg


def Pg():
    return _pg_class()()


# ---------- manifest building ----------

def _col(name, type_, nullable=True):
    mt, _ = _deps()
    return mt.Column(name=name, type=type_, nullable=nullable)


def _entity(name, columns, pk=None, fks=None):
    mt, _ = _deps()
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="shop",
        columns=columns,
        primary_key=pk,
        foreign_keys=fks or [],
        original_file_path="models/" + name + ".yml",
    )


def _pk(name, cols):
    mt, _ = _deps()
    return mt.KeyConstraint(name=name, columns=cols, enforcement="auto")


def _manifest(customer_extra_cols=None, email_name="Email", with_legacy=False):
    mt, _ = _deps()
    customer_cols = [_col("id", "bigint", nullable=False), _col(email_name, "string")]
    for c in customer_extra_cols or []:
        customer_cols.append(c)
    customer_cols.append(_col("Phone", "string"))
    nodes = {}
    nodes["entity.shop.Customer"] = _entity(
        "Customer", customer_cols, pk=_pk("pk_customer", ["id"])
    )
    nodes["entity.shop.customer_note"] = _entity(
        "customer_note",
        [_col("id", "bigint", nullable=False)],
        pk=_pk("pk_customer_note", ["id"]),
    )
    nodes["entity.shop.Order_Line"] = _entity(
        "Order_Line",
        [_col("id", "bigint", nullable=False), _col("customer_id", "bigint")],
        pk=_pk("pk_order_line", ["id"]),
        fks=[
            mt.ForeignKey(
                name="fk_order_line_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.Customer",
                referenced_columns=["id"],
                enforcement="auto",
            )
        ],
    )
    if with_legacy:
        nodes["entity.shop.legacy"] = _entity(
            "legacy", [_col("id", "bigint", nullable=False)]
        )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


# ---------- catalog building ----------

def _column_row(table, name, pos, data_type, nullable):
    return {
        "table_schema": "shop",
        "table_name": table,
        "column_name": name,
        "ordinal_position": pos,
        "data_type": data_type,
        "is_nullable": "YES" if nullable else "NO",
        "column_default": None,
        "comment": None,
        "is_identity": "NO",
    }


def _catalog(extra_email=False, with_legacy=False):
    tables = [
        {"table_schema": "shop", "table_name": "Customer", "comment": None},
        {"table_schema": "shop", "table_name": "customer_note", "comment": None},
    ]
    columns = [
        _column_row("Customer", "id", 1, "BIGINT", False),
        _column_row("Customer", "Email", 2, "VARCHAR", True),
    ]
    if extra_email:
        columns.append(_column_row("Customer", "EMAIL", 3, "VARCHAR", True))
    columns.append(_column_row("customer_note", "id", 1, "BIGINT", False))
    keys = [
        {"table_schema": "shop", "table_name": "Customer", "constraint_name": "pk_customer",
         "constraint_type": "PRIMARY KEY", "column_name": "id", "ordinal_position": 1},
        {"table_schema": "shop", "table_name": "customer_note",
         "constraint_name": "pk_customer_note", "constraint_type": "PRIMARY KEY",
         "column_name": "id", "ordinal_position": 1},
    ]
    if with_legacy:
        for t in ("Legacy", "legacy"):
            tables.append({"table_schema": "shop", "table_name": t, "comment": None})
            columns.append(_column_row(t, "id", 1, "BIGINT", False))
    return Pg().build_catalog({"tables": tables, "columns": columns, "key_constraints": keys})


# ---------- step helpers ----------

def _steps(p):
    return list(field(p, "steps"))


def _step_sig(p):
    return [
        (field(s, "kind"), field(s, "sql"), field(s, "description"), field(s, "relation_key"))
        for s in _steps(p)
    ]


def _reason_columns(step):
    out = []
    for r in field(step, "reasons") or []:
        c = field(r, "column")
        if c is not None:
            out.append(c)
    return out


def _assert_no_email_step(p):
    for s in _steps(p):
        for c in _reason_columns(s):
            assert c.lower() != "email", s
        assert "email" not in (field(s, "sql") or "").lower(), field(s, "sql")


def _assert_main_plan(p):
    steps = _steps(p)
    sqls = [field(s, "sql") or "" for s in steps]

    add_phone = [
        s for s in steps
        if field(s, "kind") == "add_column" and "Phone" in _reason_columns(s)
    ]
    assert len(add_phone) == 1, sqls
    sql = field(add_phone[0], "sql")
    assert 'shop."Customer"' in sql, sql
    assert "ADD COLUMN Phone" in sql, sql
    assert '"Phone"' not in sql, sql

    creates = [
        s for s in steps
        if field(s, "kind") == "create_table" and "CREATE TABLE shop.Order_Line" in (field(s, "sql") or "")
    ]
    assert creates, sqls

    ref_ok = any(
        'REFERENCES shop."Customer" ("id")' in q or 'REFERENCES shop."Customer" (id)' in q
        for q in sqls
    )
    assert ref_ok, sqls

    _assert_no_email_step(p)

    for s in steps:
        rk = field(s, "relation_key") or ""
        assert rk.lower() != "shop.customer_note", s
        assert "customer_note" not in (field(s, "sql") or "").lower(), field(s, "sql")


# ---------- tests ----------

def test_plan_aligns_names_with_folding_dialect():
    mt, _ = _deps()
    manifest = _manifest()
    before = copy.deepcopy(mt.manifest_to_dict(manifest))
    catalog = _catalog()

    p = migration_planner.plan(manifest, catalog, Pg())

    _assert_main_plan(p)
    assert mt.manifest_to_dict(manifest) == before


def test_case_clash_tables_unmanaged_and_same_steps():
    base = migration_planner.plan(_manifest(), _catalog(), Pg())

    p = migration_planner.plan(_manifest(), _catalog(with_legacy=True), Pg())

    assert _step_sig(p) == _step_sig(base)
    unmanaged = list(field(p, "unmanaged"))
    assert "shop.Legacy" in unmanaged, unmanaged
    assert "shop.legacy" in unmanaged, unmanaged
    assert unmanaged == sorted(unmanaged)


def test_entity_matching_clash_group_raises():
    with pytest.raises(migration_planner.PlanError) as ei:
        migration_planner.plan(_manifest(with_legacy=True), _catalog(with_legacy=True), Pg())
    msg = str(ei.value)
    assert "Legacy" in msg, msg
    assert "legacy" in msg, msg


def test_columns_clashing_by_case_both_declared_no_step():
    manifest = _manifest(customer_extra_cols=[_col("EMAIL", "string")])
    p = migration_planner.plan(manifest, _catalog(extra_email=True), Pg())
    _assert_no_email_step(p)


def test_column_ambiguous_by_case_raises():
    manifest = _manifest(email_name="email")
    with pytest.raises(migration_planner.PlanError) as ei:
        migration_planner.plan(manifest, _catalog(extra_email=True), Pg())
    msg = str(ei.value)
    assert "Email" in msg, msg
    assert "EMAIL" in msg, msg