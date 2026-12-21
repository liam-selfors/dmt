# hotdocs-criterion: sha256:0bd978599bdd69a5453e38365c994ffc71213551bfb4235aedc3f3048a15a63b
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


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


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0a1",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def test_ac_diff_008_test_mode_fk_and_stray_unique_dropped():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    def cols(mt_):
        return [
            mt_.Column(name="id", type="bigint", nullable=False),
            mt_.Column(name="customer_id", type="bigint", nullable=True),
            mt_.Column(name="code", type="string", nullable=True),
        ]

    # Desired manifest
    d_customers = mt.Node(
        unique_id="entity.shop.customers",
        resource_type="entity",
        package="shop",
        name="customers",
        schema="core",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        original_file_path="models/customers.yml",
    )
    d_orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=cols(mt),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_o_c",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customers",
                referenced_columns=["id"],
                enforcement="test",
            )
        ],
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={d_customers.unique_id: d_customers, d_orders.unique_id: d_orders},
    )

    # Catalog
    c_customers = mt.Node(
        unique_id="table.core.customers",
        resource_type="table",
        package=None,
        name="customers",
        schema="core",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        original_file_path=None,
    )
    c_orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        schema="core",
        columns=cols(mt),
        unique_keys=[mt.KeyConstraint(name="stray", columns=["code"])],
        foreign_keys=[
            mt.ForeignKey(
                name="o_c_fkey",
                columns=["customer_id"],
                ref_unique_id="table.core.customers",
                referenced_columns=["id"],
            )
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={c_customers.unique_id: c_customers, c_orders.unique_id: c_orders},
    )

    dialect = dc.BaseDialect()
    assert field(dialect.capabilities, "drop_constraint") is True

    modes = {
        "entity.shop.customers": {},
        "entity.shop.orders": {"fk_o_c": "test"},
    }

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = field(result, "changes")

    drop_names = set()
    for ch in changes:
        if field(ch, "kind") == "drop_constraint":
            detail = field(ch, "detail")
            drop_names.add(field(detail, "name"))

    assert "o_c_fkey" in drop_names, [field(c, "kind") for c in changes]
    assert "stray" in drop_names, [field(c, "kind") for c in changes]

    adds = [ch for ch in changes if field(ch, "kind") == "add_constraint"]
    assert adds == [], adds