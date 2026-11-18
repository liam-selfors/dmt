# hotdocs-criterion: sha256:24f0684793dcc154ab61b33c48a2b1666d7c02db264bc5d6811e25e7ca944f0f
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import state_compare


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(
        p for p in Path(state_compare.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _normalize(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return _normalize(dataclasses.asdict(value))
    if isinstance(value, dict):
        return {k: _normalize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize(v) for v in value]
    return value


def _build_manifest(mt):
    columns = [
        mt.Column(name="order_id", type="bigint", nullable=False),
        mt.Column(name="customer_id", type="bigint", nullable=False),
        mt.Column(name="amount", type="decimal(12,2)", tags=["money"]),
    ]
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="Customer orders",
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["order_id"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
            )
        ],
        checks=[mt.Check(name="ck_orders_1", expression="amount >= 0")],
        indexes=[mt.Index(name="ix_orders_customer_id", columns=["customer_id"])],
        original_file_path="models/orders.yml",
    )
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[mt.Column(name="customer_id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"]),
        original_file_path="models/customer.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    )


def test_load_state_returns_manifest_and_raises_on_missing(tmp_path):
    mt = _load_manifest_types()

    prod = tmp_path / "prod"
    prod.mkdir()
    empty = tmp_path / "empty"
    empty.mkdir()

    manifest = _build_manifest(mt)
    mt.write_manifest(manifest, str(prod / "manifest.json"))
    assert (prod / "manifest.json").is_file()

    loaded = state_compare.load_state(str(prod))
    assert loaded is not None
    assert _normalize(loaded) == _normalize(manifest)

    with pytest.raises(ValueError) as excinfo:
        state_compare.load_state(str(empty))
    names = [cls.__name__ for cls in type(excinfo.value).__mro__]
    assert "ManifestFormatError" in names
    assert not os.listdir(str(empty)) or not (empty / "manifest.json").exists()