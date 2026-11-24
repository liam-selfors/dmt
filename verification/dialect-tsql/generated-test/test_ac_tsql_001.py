# hotdocs-criterion: sha256:23ba16d8c0d75950d57af5d2d7d011586d6575d40762a783ac2638704fa2bfdc
import importlib.util
import os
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
    return next(
        p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen"
    )


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


def _node(mt):
    columns = [
        mt.Column(
            name="order_id",
            type="integer",
            nullable=False,
            default=None,
            identity=False,
            description="",
            classification=None,
            tags=[],
            accepted_values=None,
            meta={},
            renamed_from=None,
        ),
        mt.Column(
            name="order_code",
            type="string(20)",
            nullable=False,
            default=None,
            identity=False,
            description="",
            classification=None,
            tags=[],
            accepted_values=None,
            meta={},
            renamed_from=None,
        ),
        mt.Column(
            name="customer_id",
            type="bigint",
            nullable=False,
            default=None,
            identity=False,
            description="",
            classification=None,
            tags=[],
            accepted_values=None,
            meta={},
            renamed_from=None,
        ),
        mt.Column(
            name="amount",
            type="decimal(10,2)",
            nullable=True,
            default=None,
            identity=False,
            description="",
            classification=None,
            tags=[],
            accepted_values=None,
            meta={},
            renamed_from=None,
        ),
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
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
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
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


NAMES = ["pk_orders", "uq_orders_code", "fk_orders_customer", "ck_orders_1"]

EXPECTED = {
    None: ["native", "native", "native", "native"],
    "synapse": ["informational", "informational", "test", "test"],
    "fabric": ["informational", "informational", "informational", "test"],
}


@pytest.mark.parametrize("variant", [None, "synapse", "fabric"])
def test_resolve_enforcement_auto_modes_per_variant(variant):
    mt = _dep("manifest-types")
    core = _dep("dialect-core")
    d = dialect_tsql.dialect() if variant is None else dialect_tsql.dialect(variant)
    assert field(d, "name") == "tsql"
    assert field(d, "variant") == (variant or "sqlserver")

    node = _node(mt)
    resolved = core.resolve_enforcement(node, field(d, "capabilities"))
    modes = field(resolved, "modes")
    got = [modes[n] for n in NAMES]
    assert got == EXPECTED[variant]
    kinds = field(resolved, "kinds")
    assert kinds["pk_orders"] == "primary_key"
    assert kinds["uq_orders_code"] == "unique"
    assert kinds["fk_orders_customer"] == "foreign_key"
    assert kinds["ck_orders_1"] == "check"
    assert list(field(resolved, "errors")) == []


def test_unknown_variant_azuresql_raises_value_error_listing_variants():
    with pytest.raises(ValueError) as excinfo:
        dialect_tsql.dialect("azuresql")
    message = str(excinfo.value)
    assert "sqlserver" in message
    assert "synapse" in message
    assert "fabric" in message