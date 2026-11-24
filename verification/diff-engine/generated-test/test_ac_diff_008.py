# hotdocs-criterion: sha256:78ca710d1de998248fc9a367e286be785c8aac41580501f768dc98e534465855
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _build(mt):
    # Desired manifest
    customers = mt.Node(
        unique_id="entity.shop.customers",
        resource_type="entity",
        package="shop",
        name="customers",
        schema="core",
        columns=[
            mt.Column(name="customer_id", type="bigint", nullable=False),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_customers", columns=["customer_id"], enforcement="native"
        ),
        original_file_path="models/customers.yml",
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
            mt.Column(name="code", type="string(20)", nullable=False),
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_o_c",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customers",
                referenced_columns=["customer_id"],
                enforcement="test",
            )
        ],
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customers.unique_id: customers, orders.unique_id: orders},
    )

    # Catalog
    cat_customers = mt.Node(
        unique_id="table.core.customers",
        resource_type="table",
        package=None,
        name="customers",
        schema="core",
        columns=[
            mt.Column(
                name="customer_id",
                type="bigint",
                nullable=False,
                meta={"physical_type": "BIGINT"},
            ),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_customers", columns=["customer_id"], enforcement="auto"
        ),
        original_file_path=None,
    )
    cat_orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        schema="core",
        columns=[
            mt.Column(
                name="order_id",
                type="bigint",
                nullable=False,
                meta={"physical_type": "BIGINT"},
            ),
            mt.Column(
                name="customer_id",
                type="bigint",
                nullable=False,
                meta={"physical_type": "BIGINT"},
            ),
            mt.Column(
                name="code",
                type="string(20)",
                nullable=False,
                meta={"physical_type": "VARCHAR(20)"},
            ),
        ],
        unique_keys=[
            mt.KeyConstraint(name="stray", columns=["code"], enforcement="auto")
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="o_c_fkey",
                columns=["customer_id"],
                ref_unique_id="table.core.customers",
                referenced_columns=["customer_id"],
            )
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={cat_customers.unique_id: cat_customers, cat_orders.unique_id: cat_orders},
    )
    return manifest, catalog


def test_ac_diff_008_test_mode_match_and_stray_key_are_dropped():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    manifest, catalog = _build(mt)
    dialect = dc.BaseDialect()
    modes = {
        "entity.shop.customers": {"pk_customers": "native"},
        "entity.shop.orders": {"fk_o_c": "test"},
    }

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    drops = [c for c in changes if field(c, "kind") == "drop_constraint"]
    dropped_names = set()
    for c in drops:
        detail = field(c, "detail")
        dropped_names.add(field(detail, "name"))

    assert "o_c_fkey" in dropped_names, changes
    assert "stray" in dropped_names, changes

    adds = [c for c in changes if field(c, "kind") == "add_constraint"]
    assert adds == [], adds