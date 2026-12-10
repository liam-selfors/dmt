# hotdocs-criterion: sha256:80058c8b42d8a12a503ab47cddd73d4b628880d73fa1f1386721c9b3a5a2a9b9
"""AC-DBX-001: Databricks enforcement resolution for auto constraints.

Given dialect()
When resolve_enforcement runs on a node with primary key, unique key,
foreign key and check, all auto
Then the modes are informational, test, informational, native; and
inline.check is false
"""
import importlib.util
import sys
from pathlib import Path

import dialect_databricks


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
        p for p in Path(dialect_databricks.__file__).resolve().parents
        if p.name == "gen"
    )


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(path, module_name)


def _build_node(mt):
    customer = mt.Column(name="customer_id", type="bigint", nullable=False)
    order_id = mt.Column(name="order_id", type="bigint", nullable=False)
    code = mt.Column(name="order_code", type="string", nullable=False)
    amount = mt.Column(name="amount", type="decimal(10,2)", nullable=True)
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[order_id, code, customer, amount],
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
                enforcement="auto",
            )
        ],
        checks=[
            mt.Check(
                name="ck_orders_amount",
                expression="amount >= 0",
                enforcement="auto",
            )
        ],
        original_file_path="models/orders.yml",
    )


def test_ac_dbx_001_auto_modes_and_inline_check():
    d = dialect_databricks.dialect()
    assert field(d, "name") == "databricks"

    dialect_core = _load_dep("dialect-core")
    mt = _load_dep("manifest-types")

    node = _build_node(mt)
    caps = field(d, "capabilities")

    resolved = dialect_core.resolve_enforcement(node, caps)
    modes = field(resolved, "modes")

    assert modes["pk_orders"] == "informational"
    assert modes["uq_orders_code"] == "test"
    assert modes["fk_orders_customer"] == "informational"
    assert modes["ck_orders_amount"] == "native"

    kinds = field(resolved, "kinds")
    assert kinds["pk_orders"] == "primary_key"
    assert kinds["uq_orders_code"] == "unique"
    assert kinds["fk_orders_customer"] == "foreign_key"
    assert kinds["ck_orders_amount"] == "check"

    inline = field(caps, "inline")
    assert field(inline, "check") is False