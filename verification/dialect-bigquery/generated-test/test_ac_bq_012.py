# hotdocs-criterion: sha256:c9ef2d5544b2d240201d1bb73d5f39e1ca81dc7a3917867f032dbf027fbd580c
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen"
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


def _orders_node():
    mt = _load_dependency("manifest-types")
    column = mt.Column(
        name="id",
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
    )
    pk = mt.KeyConstraint(name="pk_orders", columns=["id"], enforcement="auto")
    node = mt.Node(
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
        columns=[column],
        primary_key=pk,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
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
    assert list(d.add_constraint(o, "primary_key", field(o, "primary_key"), "informational")) == [
        "ALTER TABLE core.orders ADD PRIMARY KEY (id) NOT ENFORCED"
    ]