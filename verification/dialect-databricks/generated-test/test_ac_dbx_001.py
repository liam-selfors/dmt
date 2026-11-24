# hotdocs-criterion: sha256:1d00f79e0bc23a11017b8d2c5f3c933aa7f719071ab03068eaa19e9e870417c8
import importlib.util
import os
import sys
from pathlib import Path

import dialect_databricks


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
        p for p in Path(dialect_databricks.__file__).resolve().parents if p.name == "gen"
    )


def _dep(slug):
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


def _build_node(mt):
    columns = [
        mt.Column(name="order_id", type="bigint", nullable=False),
        mt.Column(name="order_code", type="string", nullable=False),
        mt.Column(name="customer_id", type="bigint", nullable=False),
        mt.Column(name="amount", type="decimal(10,2)", nullable=True),
    ]
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=columns,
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


def test_ac_dbx_001_resolve_enforcement_auto_modes():
    d = dialect_databricks.dialect()
    dialect_core = _dep("dialect-core")
    manifest_types = _dep("manifest-types")

    node = _build_node(manifest_types)
    caps = field(d, "capabilities")
    resolved = dialect_core.resolve_enforcement(node, caps)

    modes = field(resolved, "modes")
    assert modes["pk_orders"] == "informational"
    assert modes["uq_orders_code"] == "test"
    assert modes["fk_orders_customer"] == "informational"
    assert modes["ck_orders_1"] == "native"

    inline = field(caps, "inline")
    check_inline = inline["check"] if isinstance(inline, dict) else getattr(inline, "check")
    assert check_inline is False