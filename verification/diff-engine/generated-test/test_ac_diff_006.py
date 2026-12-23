# hotdocs-criterion: sha256:f76600db0c5b383cd116f2fe6873f3797de9e8a41c94008f8eba7cadea08f01b
import importlib.util
import sys
from pathlib import Path

import pytest

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_gen_dirs():
    seen = []

    def add(p):
        try:
            p = p.resolve()
        except OSError:
            return
        if p.is_dir() and p not in seen:
            seen.append(p)

    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            add(p)
    for p in here.parents:
        add(p / "gen")
    add(Path.cwd() / "gen")
    for entry in sys.path:
        if not entry:
            continue
        ep = Path(entry)
        if ep.name == "gen":
            add(ep)
        for p in [ep] + list(ep.parents):
            if p.name == "gen":
                add(p)
            add(p / "gen")
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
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
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


@pytest.fixture(scope="module")
def deps():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")
    return mt, dc


def _col(mt, name, type_text, physical=None, nullable=False):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return mt.Column(name=name, type=type_text, nullable=nullable, meta=meta)


def _desired_manifest(mt):
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            _col(mt, "id", "bigint"),
            _col(mt, "ref", "string"),
            _col(mt, "customer_id", "bigint"),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"], enforcement="native"),
        unique_keys=[
            mt.KeyConstraint(name="uq_orders_ref", columns=["ref"], enforcement="informational")
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="source.shop.core.customer",
                referenced_columns=["id"],
                enforcement="native",
            )
        ],
        original_file_path="models/orders.yml",
    )
    customer = mt.Node(
        unique_id="source.shop.core.customer",
        resource_type="source",
        package="shop",
        name="customer",
        schema="core",
        source_name="core",
        columns=[_col(mt, "id", "bigint")],
        original_file_path="models/sources.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={orders.unique_id: orders, customer.unique_id: customer},
    )


def _catalog(mt, ref_table):
    orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        schema="core",
        columns=[
            _col(mt, "id", "bigint", "BIGINT"),
            _col(mt, "ref", "string", "VARCHAR"),
            _col(mt, "customer_id", "bigint", "BIGINT"),
        ],
        primary_key=mt.KeyConstraint(name="orders_id_pkey", columns=["ID"]),
        unique_keys=[mt.KeyConstraint(name="orders_ref_key", columns=["ref"])],
        foreign_keys=[
            mt.ForeignKey(
                name="x_fk",
                columns=["customer_id"],
                ref_unique_id="table.core." + ref_table,
                referenced_columns=["id"],
            )
        ],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={orders.unique_id: orders},
    )


MODES = {
    "entity.shop.orders": {
        "pk_orders": "native",
        "uq_orders_ref": "informational",
        "fk_orders_customer": "native",
    }
}

CONSTRAINT_KINDS = {"add_constraint", "drop_constraint", "validate_constraint"}


def _constraint_changes(change_set):
    return [c for c in field(change_set, "changes") if field(c, "kind") in CONSTRAINT_KINDS]


def _summary(changes):
    return [(field(c, "kind"), field(c, "constraint"), field(c, "detail")) for c in changes]


def test_structurally_matched_constraints_produce_no_changes(deps):
    mt, dc = deps
    result = diff_engine.diff(_desired_manifest(mt), _catalog(mt, "customer"), dc.BaseDialect(), MODES)
    changes = _constraint_changes(result)
    assert changes == [], _summary(changes)


def test_foreign_key_with_different_referenced_table_is_replaced(deps):
    mt, dc = deps
    result = diff_engine.diff(_desired_manifest(mt), _catalog(mt, "client"), dc.BaseDialect(), MODES)
    changes = _constraint_changes(result)
    summary = _summary(changes)

    adds = [
        c for c in changes
        if field(c, "kind") == "add_constraint" and field(c, "constraint") == "fk_orders_customer"
    ]
    assert len(adds) == 1, summary
    assert field(adds[0], "detail")["mode"] == "native", summary

    drops = [
        c for c in changes
        if field(c, "kind") == "drop_constraint" and field(c, "detail").get("name") == "x_fk"
    ]
    assert len(drops) == 1, summary

    for c in changes:
        assert field(c, "constraint") not in ("pk_orders", "uq_orders_ref"), summary
        if field(c, "kind") == "drop_constraint":
            assert field(c, "detail").get("name") not in ("orders_id_pkey", "orders_ref_key"), summary