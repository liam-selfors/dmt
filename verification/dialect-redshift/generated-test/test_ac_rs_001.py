# hotdocs-criterion: sha256:cb862ab70437d51889bf81df902844058629c2588d5fcc13bc2798b557010866
import importlib.util
import os
import sys
from pathlib import Path

import dialect_redshift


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
        p for p in Path(dialect_redshift.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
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
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="code", type="string(20)", nullable=False),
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
        columns=columns,
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["id"], enforcement="auto"
        ),
        unique_keys=[
            mt.KeyConstraint(
                name="uq_orders_code", columns=["code"], enforcement="auto"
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
                name="ck_orders_amount", expression="amount >= 0", enforcement="auto"
            )
        ],
        original_file_path="models/orders.yml",
    )


def test_ac_rs_001_auto_modes_resolve_to_redshift_defaults():
    d = dialect_redshift.dialect()
    dialect_core = _load_dependency("dialect-core")
    manifest_types = _load_dependency("manifest-types")

    node = _build_node(manifest_types)
    resolved = dialect_core.resolve_enforcement(node, field(d, "capabilities"))

    modes = dict(field(resolved, "modes"))
    assert modes == {
        "pk_orders": "informational",
        "uq_orders_code": "informational",
        "fk_orders_customer": "informational",
        "ck_orders_amount": "test",
    }

    kinds = dict(field(resolved, "kinds"))
    assert kinds["pk_orders"] == "primary_key"
    assert kinds["uq_orders_code"] == "unique"
    assert kinds["fk_orders_customer"] == "foreign_key"
    assert kinds["ck_orders_amount"] == "check"