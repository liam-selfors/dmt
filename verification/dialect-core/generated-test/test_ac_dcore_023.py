# hotdocs-criterion: sha256:18d7904b5729468df4b52e9913a30e498b29e0297a336e57ab913eadd43d93c0
"""AC-DCORE-023: BaseDialect.fold_identifier and with_stored_names (R-DCORE-015)."""

import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _text(value):
    if isinstance(value, (list, tuple)):
        return "\n".join(value)
    return value


def _build():
    mt = _manifest_types()
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="Customer",
        database=None,
        schema="shop",
        source_name=None,
        description="",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        original_file_path="models/customer.yml",
    )
    fk = mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["id"],
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="shop",
        source_name=None,
        description="",
        columns=[mt.Column(name="customer_id", type="bigint", nullable=False)],
        foreign_keys=[fk],
        original_file_path="models/orders.yml",
    )
    m = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )
    return m, customer, orders, fk


def test_ac_dcore_023_with_stored_names():
    m, customer, orders, fk = _build()
    d = dialect_core.BaseDialect()
    d.bind(m)
    q = d.with_stored_names({"Customer", "Email"})

    assert d.fold_identifier("Customer") == "Customer"
    assert type(q) is dialect_core.BaseDialect

    # q's bound manifest is m: a foreign key on q resolves its target through m.
    q_body = _text(q.constraint_body("foreign_key", fk))
    assert 'REFERENCES shop."Customer" (id)' in q_body

    assert q.quote_identifier("Customer") == '"Customer"'
    assert q.quote_identifier("customer") == "customer"
    assert q.quote_identifier("select") == '"select"'

    # The original is unchanged.
    assert d.quote_identifier("Customer") == "Customer"
    d_body = _text(d.constraint_body("foreign_key", fk))
    assert "REFERENCES shop.Customer (id)" in d_body

    assert q.relation(customer) == 'shop."Customer"'