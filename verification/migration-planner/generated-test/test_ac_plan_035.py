# hotdocs-criterion: sha256:8453e01dbd9ccee85981a72a118219286840f274c9fb8d66536b35b7d3e760c9
import copy
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_candidates():
    seen = []

    def add(p):
        try:
            p = Path(p).resolve()
        except Exception:
            return
        if p.is_dir() and p not in seen:
            seen.append(p)

    mp_file = Path(migration_planner.__file__).resolve()
    for p in mp_file.parents:
        if p.name == "gen":
            add(p)
    for p in [mp_file.parent] + list(mp_file.parents):
        add(p / "gen")
    here = Path(__file__).resolve()
    for p in [here.parent] + list(here.parents):
        add(p / "gen")
    add(Path.cwd() / "gen")
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if path is None:
        if existing is not None:
            return existing
        pytest.fail("cannot locate dependency " + slug)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


_CACHE = {}


def _mods():
    if "mt" not in _CACHE:
        mt = _dep("manifest-types")
        dc = _dep("dialect-core")

        class Pg(dc.BaseDialect):
            name = "postgres"

            def fold_identifier(self, name):
                return name.lower()

        _CACHE["mt"] = mt
        _CACHE["dc"] = dc
        _CACHE["Pg"] = Pg
    return _CACHE["mt"], _CACHE["dc"], _CACHE["Pg"]


def Pg():
    return _mods()[2]()


# ---------------------------------------------------------------- catalogs


def _catalog_rows(extra_email_col=False, legacy=False):
    tables = [
        {"table_schema": "shop", "table_name": "Customer", "comment": None},
        {"table_schema": "shop", "table_name": "customer_note", "comment": None},
    ]
    columns = [
        {"table_schema": "shop", "table_name": "Customer", "column_name": "id",
         "ordinal_position": 1, "data_type": "BIGINT", "is_nullable": "NO",
         "column_default": None, "comment": None, "is_identity": "NO"},
        {"table_schema": "shop", "table_name": "Customer", "column_name": "Email",
         "ordinal_position": 2, "data_type": "VARCHAR", "is_nullable": "YES",
         "column_default": None, "comment": None, "is_identity": "NO"},
        {"table_schema": "shop", "table_name": "customer_note", "column_name": "id",
         "ordinal_position": 1, "data_type": "BIGINT", "is_nullable": "NO",
         "column_default": None, "comment": None, "is_identity": "NO"},
    ]
    if extra_email_col:
        columns.append(
            {"table_schema": "shop", "table_name": "Customer", "column_name": "EMAIL",
             "ordinal_position": 3, "data_type": "VARCHAR", "is_nullable": "YES",
             "column_default": None, "comment": None, "is_identity": "NO"})
    keys = [
        {"table_schema": "shop", "table_name": "Customer", "constraint_name": "pk_customer",
         "constraint_type": "PRIMARY KEY", "column_name": "id", "ordinal_position": 1},
        {"table_schema": "shop", "table_name": "customer_note",
         "constraint_name": "pk_customer_note", "constraint_type": "PRIMARY KEY",
         "column_name": "id", "ordinal_position": 1},
    ]
    if legacy:
        for tname in ("Legacy", "legacy"):
            tables.append({"table_schema": "shop", "table_name": tname, "comment": None})
            columns.append(
                {"table_schema": "shop", "table_name": tname, "column_name": "id",
                 "ordinal_position": 1, "data_type": "BIGINT", "is_nullable": "YES",
                 "column_default": None, "comment": None, "is_identity": "NO"})
    return {
        "tables": tables,
        "columns": columns,
        "key_constraints": keys,
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
    }


def _catalog(**kw):
    return Pg().build_catalog(_catalog_rows(**kw))


# ---------------------------------------------------------------- manifests


def _entity(name, columns, pk_name, foreign_keys=None):
    mt = _mods()[0]
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="shop",
        source_name=None,
        description="",
        columns=columns,
        primary_key=mt.KeyConstraint(name=pk_name, columns=["id"], enforcement="auto"),
        foreign_keys=foreign_keys or [],
        original_file_path="models/shop.yml",
    )


def _manifest(customer_cols=("Email",), with_legacy=False):
    mt = _mods()[0]
    cust_columns = [mt.Column(name="id", type="bigint", nullable=False)]
    for c in customer_cols:
        cust_columns.append(mt.Column(name=c, type="string", nullable=True))
    cust_columns.append(mt.Column(name="Phone", type="string", nullable=True))
    customer = _entity("Customer", cust_columns, "pk_customer")
    note = _entity("customer_note", [mt.Column(name="id", type="bigint", nullable=False)],
                   "pk_customer_note")
    order_line = _entity(
        "Order_Line",
        [mt.Column(name="id", type="bigint", nullable=False),
         mt.Column(name="customer_id", type="bigint", nullable=True)],
        "pk_order_line",
        foreign_keys=[mt.ForeignKey(
            name="fk_order_line_customer", columns=["customer_id"],
            ref_unique_id="entity.shop.Customer", referenced_columns=["id"],
            enforcement="native")],
    )
    nodes = {n.unique_id: n for n in (customer, note, order_line)}
    if with_legacy:
        leg = _entity("legacy", [mt.Column(name="id", type="bigint", nullable=False)],
                      "pk_legacy")
        nodes[leg.unique_id] = leg
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


# ---------------------------------------------------------------- helpers


def _steps(p):
    return list(field(p, "steps"))


def _step_columns(step):
    return [field(r, "column") for r in (field(step, "reasons") or [])]


def _sig(p):
    return [
        (field(s, "phase"), field(s, "kind"), field(s, "classification"),
         field(s, "unique_id"), field(s, "relation_key"), field(s, "sql"),
         field(s, "description"))
        for s in _steps(p)
    ]


def _assert_core_plan(p, email_names=("Email",)):
    steps = _steps(p)

    add_phone = [s for s in steps if field(s, "kind") == "add_column"
                 and "Phone" in _step_columns(s)]
    assert len(add_phone) == 1, _sig(p)
    sql = field(add_phone[0], "sql")
    assert 'shop."Customer"' in sql, sql
    assert "ADD COLUMN Phone" in sql, sql

    creates = [s for s in steps if field(s, "kind") == "create_table"]
    assert any("CREATE TABLE shop.Order_Line" in field(s, "sql") for s in creates), _sig(p)

    all_sql = [field(s, "sql") for s in steps]
    assert any(
        'REFERENCES shop."Customer" (id)' in q or 'REFERENCES shop."Customer" ("id")' in q
        for q in all_sql
    ), all_sql

    for s in steps:
        cols = _step_columns(s)
        for name in email_names:
            assert name not in cols, _sig(p)
        assert "email" not in field(s, "sql").lower(), field(s, "sql")
        assert field(s, "unique_id") != "entity.shop.customer_note", _sig(p)
        assert "customer_note" not in (field(s, "relation_key") or ""), _sig(p)
        assert "customer_note" not in field(s, "sql"), field(s, "sql")


# ---------------------------------------------------------------- tests


def test_plan_aligns_stored_names_and_leaves_manifest_unchanged():
    mt = _mods()[0]
    manifest = _manifest()
    before = copy.deepcopy(manifest)
    before_dict = mt.manifest_to_dict(manifest)

    p = migration_planner.plan(manifest, _catalog(), Pg())
    _assert_core_plan(p)

    assert manifest == before
    assert mt.manifest_to_dict(manifest) == before_dict


def test_case_clash_tables_are_unmanaged_and_plan_unchanged():
    base = migration_planner.plan(_manifest(), _catalog(), Pg())
    p = migration_planner.plan(_manifest(), _catalog(legacy=True), Pg())

    _assert_core_plan(p)
    assert _sig(p) == _sig(base)

    unmanaged = list(field(p, "unmanaged"))
    assert "shop.Legacy" in unmanaged, unmanaged
    assert "shop.legacy" in unmanaged, unmanaged
    assert unmanaged == sorted(unmanaged)


def test_model_declaring_clashing_entity_raises():
    with pytest.raises(migration_planner.PlanError) as exc:
        migration_planner.plan(_manifest(with_legacy=True), _catalog(legacy=True), Pg())
    msg = str(exc.value)
    assert "Legacy" in msg, msg
    assert "legacy" in msg, msg


def test_columns_differing_only_in_case_match_exactly():
    manifest = _manifest(customer_cols=("Email", "EMAIL"))
    before = copy.deepcopy(manifest)
    p = migration_planner.plan(manifest, _catalog(extra_email_col=True), Pg())
    _assert_core_plan(p, email_names=("Email", "EMAIL", "email"))
    assert manifest == before


def test_column_matching_two_case_variants_raises():
    with pytest.raises(migration_planner.PlanError) as exc:
        migration_planner.plan(
            _manifest(customer_cols=("email",)), _catalog(extra_email_col=True), Pg())
    msg = str(exc.value)
    assert "Email" in msg, msg
    assert "EMAIL" in msg, msg