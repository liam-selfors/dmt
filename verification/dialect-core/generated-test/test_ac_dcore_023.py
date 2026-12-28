# hotdocs-criterion: sha256:9237a1c5fdf4664caf9097c65e621c8d2124b370ece9b2cfe0b9ca87454d2093
"""AC-DCORE-023: BaseDialect.fold_identifier and with_stored_names (R-DCORE-015)."""

import importlib.util
import sys
from pathlib import Path

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _build_manifest(mt):
    customer = mt.Node(
        unique_id="table.shop.customer",
        resource_type="table",
        name="Customer",
        schema="shop",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
    )
    orders = mt.Node(
        unique_id="table.shop.orders",
        resource_type="table",
        name="orders",
        schema="shop",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint"),
        ],
    )
    m = mt.Manifest(
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )
    return m, customer, orders


def test_ac_dcore_023_with_stored_names():
    mt = _dependency("manifest-types")
    m, customer, orders = _build_manifest(mt)

    d = dialect_core.BaseDialect()
    bound = d.bind(m)
    assert bound is d

    q = d.with_stored_names({"Customer", "Email"})

    # fold_identifier in the base returns the name unchanged
    assert d.fold_identifier("Customer") == "Customer"

    # same class, a copy
    assert type(q) is dialect_core.BaseDialect
    assert q is not d
    assert q.quoting == d.quoting

    # quoting on the copy
    assert q.quote_identifier("Customer") == '"Customer"'
    assert q.quote_identifier("customer") == "customer"
    assert q.quote_identifier("select") == '"select"'

    # original unchanged
    assert d.quote_identifier("Customer") == "Customer"
    assert d.relation(customer) == "shop.Customer"

    # relation through the copy
    assert q.relation(customer) == 'shop."Customer"'

    # q's bound manifest is m: rendering a foreign key resolves its target
    # through the bound manifest (an unbound dialect would raise ValueError)
    fk = mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="table.shop.customer",
        referenced_columns=["id"],
    )
    statements = q.add_constraint(orders, "foreign_key", fk, "native")
    assert isinstance(statements, list)
    joined = "\n".join(statements)
    assert 'REFERENCES shop."Customer" (id)' in joined

    # and the original still renders the same target unquoted
    original = "\n".join(d.add_constraint(orders, "foreign_key", fk, "native"))
    assert "REFERENCES shop.Customer (id)" in original