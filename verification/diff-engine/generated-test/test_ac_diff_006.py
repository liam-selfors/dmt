# hotdocs-criterion: sha256:06a9e9413efbbe1892dac3d1bb42203700521028415755ba680da8357d409657
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_candidates():
    here = Path(diff_engine.__file__).resolve()
    seen = []
    for p in here.parents:
        if p.name == "gen" and p not in seen:
            seen.append(p)
    for p in here.parents:
        g = p / "gen"
        if g.is_dir() and g not in seen:
            seen.append(g)
    g = Path(os.getcwd()).resolve() / "gen"
    if g.is_dir() and g not in seen:
        seen.append(g)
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
    raise AssertionError("cannot locate dependency " + repr(slug))


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    path = _dep_path(slug)
    return load_module(str(path), module_name)


def _deps():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    return mt, dc


def _col(mt, name, type_text, physical=None):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return mt.Column(name=name, type=type_text, nullable=False, meta=meta)


def _desired_manifest(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[_col(mt, "id", "bigint")],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"], enforcement="native"),
        original_file_path="models/customer.yml",
    )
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
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
                enforcement="native",
            )
        ],
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )


def _catalog(mt, fk_ref_unique_id):
    customer = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        package=None,
        name="customer",
        schema="core",
        columns=[_col(mt, "id", "bigint", "BIGINT")],
        primary_key=mt.KeyConstraint(name="customer_pkey", columns=["id"]),
        original_file_path=None,
    )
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
                ref_unique_id=fk_ref_unique_id,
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
        nodes={"table.core.customer": customer, "table.core.orders": orders},
    )


MODES = {
    "entity.shop.orders": {
        "pk_orders": "native",
        "uq_orders_ref": "informational",
        "fk_orders_customer": "native",
    },
    "entity.shop.customer": {"pk_customer": "native"},
}

CONSTRAINT_KINDS = {"add_constraint", "drop_constraint", "validate_constraint"}


def _constraint_changes(change_set):
    return [c for c in field(change_set, "changes") if field(c, "kind") in CONSTRAINT_KINDS]


def _detail(c):
    d = field(c, "detail")
    return d if d is not None else {}


def test_structural_match_yields_no_constraint_changes():
    mt, dc = _deps()
    result = diff_engine.diff(
        _desired_manifest(mt), _catalog(mt, "table.core.customer"), dc.BaseDialect(), MODES
    )
    changes = _constraint_changes(result)
    assert changes == [], [field(c, "message") for c in changes]


def test_fk_with_different_referenced_relation_is_replaced():
    mt, dc = _deps()
    result = diff_engine.diff(
        _desired_manifest(mt), _catalog(mt, "table.core.client"), dc.BaseDialect(), MODES
    )
    changes = _constraint_changes(result)

    adds = [
        c for c in changes
        if field(c, "kind") == "add_constraint"
        and field(c, "constraint") == "fk_orders_customer"
    ]
    assert len(adds) == 1, [field(c, "message") for c in changes]
    assert _detail(adds[0])["mode"] == "native"

    drops = [
        c for c in changes
        if field(c, "kind") == "drop_constraint"
        and _detail(c).get("name") == "x_fk"
    ]
    assert len(drops) == 1, [field(c, "message") for c in changes]

    for c in changes:
        assert field(c, "constraint") not in ("pk_orders", "uq_orders_ref")
        assert _detail(c).get("name") not in ("orders_id_pkey", "orders_ref_key")