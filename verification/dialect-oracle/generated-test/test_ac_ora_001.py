# hotdocs-criterion: sha256:38c24627977abcfbace018ed64a90d32945873db727670e8dba0afaa444d7000
import importlib.util
import sys
from pathlib import Path

import dialect_oracle


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dialect_oracle.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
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


def _node(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[mt.Column(name="customer_id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(
            name="pk_customer", columns=["customer_id"], enforcement="auto"
        ),
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="order_code", type="string(20)", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(10,2)", nullable=True),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["order_id"], enforcement="auto"
        ),
        unique_keys=[
            mt.KeyConstraint(
                name="uq_orders_code", columns=["order_code"], enforcement="auto"
            )
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
                on_delete="no_action",
                on_update="no_action",
                cardinality="many_to_one",
                optional=False,
                enforcement="auto",
            )
        ],
        checks=[
            mt.Check(name="ck_orders_1", expression="amount >= 0", enforcement="auto")
        ],
        original_file_path="models/orders.yml",
    )
    return customer, orders


def test_ac_ora_001_all_constraint_kinds_native_and_non_transactional_ddl():
    core = _dependency("dialect-core")
    mt = _dependency("manifest-types")

    d = dialect_oracle.dialect()
    assert field(d, "name") == "oracle"
    assert field(d, "variant") is None

    caps = field(d, "capabilities")
    assert field(caps, "transactional_ddl") is False

    customer, orders = _node(mt)
    resolved = core.resolve_enforcement(orders, caps)

    errors = field(resolved, "errors")
    assert list(errors) == []

    modes = field(resolved, "modes")
    kinds = field(resolved, "kinds")

    expected = {
        "pk_orders": "primary_key",
        "uq_orders_code": "unique",
        "fk_orders_customer": "foreign_key",
        "ck_orders_1": "check",
    }
    for name, kind in expected.items():
        assert name in modes, name
        assert modes[name] == "native", (name, modes[name])
        assert kinds[name] == kind, (name, kinds[name])
    assert set(modes) == set(expected)