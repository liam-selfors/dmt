# hotdocs-criterion: sha256:f88bf182c7f051171109579ce8a7ca56710bd659809b5ea955316e7883b5f51d
import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_tsql


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen")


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
    columns = [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="customer_id", type="bigint", nullable=True),
        mt.Column(name="code", type="string(20)", nullable=True),
        mt.Column(name="amount", type="decimal(10,2)", nullable=True),
    ]
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"], enforcement="auto"),
        unique_keys=[mt.KeyConstraint(name="uq_orders_code", columns=["code"], enforcement="auto")],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
                enforcement="auto",
            )
        ],
        checks=[mt.Check(name="ck_orders_amount", expression="amount >= 0", enforcement="auto")],
        original_file_path="models/orders.yml",
    )


EXPECTED = {
    None: {
        "pk_orders": "native",
        "uq_orders_code": "native",
        "fk_orders_customer": "native",
        "ck_orders_amount": "native",
    },
    "synapse": {
        "pk_orders": "informational",
        "uq_orders_code": "informational",
        "fk_orders_customer": "test",
        "ck_orders_amount": "test",
    },
    "fabric": {
        "pk_orders": "informational",
        "uq_orders_code": "informational",
        "fk_orders_customer": "informational",
        "ck_orders_amount": "test",
    },
}


@pytest.mark.parametrize("variant", [None, "synapse", "fabric"])
def test_auto_enforcement_resolves_per_variant(variant):
    d = dialect_tsql.dialect() if variant is None else dialect_tsql.dialect(variant)
    assert field(d, "variant") == (variant or "sqlserver")
    dc = _dependency("dialect-core")
    mt = _dependency("manifest-types")
    node = _node(mt)
    resolved = dc.resolve_enforcement(node, field(d, "capabilities"))
    modes = dict(field(resolved, "modes"))
    assert modes == EXPECTED[variant]
    kinds = dict(field(resolved, "kinds"))
    assert kinds["pk_orders"] == "primary_key"
    assert kinds["uq_orders_code"] == "unique"
    assert kinds["fk_orders_customer"] == "foreign_key"
    assert kinds["ck_orders_amount"] == "check"


def test_unknown_variant_raises_value_error_naming_variants():
    with pytest.raises(ValueError) as info:
        dialect_tsql.dialect("azuresql")
    message = str(info.value)
    assert "sqlserver" in message
    assert "synapse" in message
    assert "fabric" in message