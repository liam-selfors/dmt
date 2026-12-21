# hotdocs-criterion: sha256:4e2092719061d0cb036cf54a1b094e29665623f05c5189bc745394f7216131d4
import importlib.util
import os
import sys
from pathlib import Path

import dialect_bigquery


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(
        p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _orders_node():
    mt = _manifest_types()
    col = mt.Column(name="id", type="integer", nullable=False)
    pk = mt.KeyConstraint(name="pk_orders", columns=["id"])
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[col],
        primary_key=pk,
        original_file_path="models/orders.yml",
    )
    return node, pk


def test_ac_bq_012_create_schema_and_add_primary_key():
    d = dialect_bigquery.dialect()

    assert list(d.create_schema("core")) == ["CREATE SCHEMA IF NOT EXISTS core"]
    assert list(d.create_schema("core", "my-proj")) == [
        "CREATE SCHEMA IF NOT EXISTS `my-proj`.core"
    ]

    o, pk = _orders_node()
    assert list(d.add_constraint(o, "primary_key", pk, "informational")) == [
        "ALTER TABLE core.orders ADD PRIMARY KEY (id) NOT ENFORCED"
    ]