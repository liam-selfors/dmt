# hotdocs-criterion: sha256:5d81d8bd76262ac552abbd2d74f3675bf1e3c377eef90e83e3b06376f07de528
import importlib.util
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0a1",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test-invocation",
    }


def test_ac_diff_008_test_mode_fk_and_stray_unique_are_dropped():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    # Desired manifest
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[
            mt.Column(name="customer_id", type="bigint", nullable=False),
        ],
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
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="code", type="string(20)", nullable=True),
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_o_c",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
                enforcement="test",
            )
        ],
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )

    # Catalog
    cat_customer = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        name="customer",
        schema="core",
        columns=[
            mt.Column(name="customer_id", type="bigint", nullable=False,
                      meta={"physical_type": "BIGINT"}),
        ],
        original_file_path=None,
    )
    cat_orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        name="orders",
        schema="core",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False,
                      meta={"physical_type": "BIGINT"}),
            mt.Column(name="customer_id", type="bigint", nullable=False,
                      meta={"physical_type": "BIGINT"}),
            mt.Column(name="code", type="string(20)", nullable=True,
                      meta={"physical_type": "VARCHAR(20)"}),
        ],
        unique_keys=[mt.KeyConstraint(name="stray", columns=["code"])],
        foreign_keys=[
            mt.ForeignKey(
                name="o_c_fkey",
                columns=["customer_id"],
                ref_unique_id="table.core.customer",
                referenced_columns=["customer_id"],
            )
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.customer": cat_customer, "table.core.orders": cat_orders},
    )

    dialect = dc.BaseDialect()
    assert field(dialect.capabilities, "drop_constraint") is True

    modes = {
        "entity.shop.customer": {},
        "entity.shop.orders": {"fk_o_c": "test"},
    }

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    drop_names = set()
    for ch in changes:
        if field(ch, "kind") == "drop_constraint":
            drop_names.add(field(field(ch, "detail"), "name"))

    assert "o_c_fkey" in drop_names, changes
    assert "stray" in drop_names, changes

    adds = [ch for ch in changes if field(ch, "kind") == "add_constraint"]
    assert adds == [], adds