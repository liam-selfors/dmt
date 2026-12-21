# hotdocs-criterion: sha256:19a1fa11af4f7d8004149400753c44a4e23aaf7bf9c6f6e6a3719025e3ec8f76
"""AC-DCORE-006: create_table renders constraints in item order after the columns.

Covers: R-DCORE-006
"""
import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest

import dialect_core


TYPE_NAMES = ("Manifest", "Node", "Column", "KeyConstraint", "ForeignKey")


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _has_types(module):
    if module is None:
        return False
    try:
        return all(isinstance(getattr(module, n, None), type) for n in TYPE_NAMES)
    except Exception:
        return False


def _sample_catalog():
    """Ask the component itself for a catalog, so its own manifest-types is loaded."""
    rows = {
        "tables": [
            {"table_schema": "core", "table_name": "customer", "comment": None},
            {"table_schema": "core", "table_name": "orders", "comment": None},
        ],
        "columns": [
            {
                "table_schema": "core",
                "table_name": "customer",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "BIGINT",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
            {
                "table_schema": "core",
                "table_name": "orders",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "BIGINT",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
            {
                "table_schema": "core",
                "table_name": "orders",
                "column_name": "customer_id",
                "ordinal_position": 2,
                "data_type": "BIGINT",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
        ],
        "key_constraints": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "constraint_name": "pk_orders",
                "constraint_type": "PRIMARY KEY",
                "column_name": "id",
                "ordinal_position": 1,
            },
        ],
        "foreign_keys": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "constraint_name": "fk_orders_customer",
                "column_name": "customer_id",
                "ordinal_position": 1,
                "ref_schema": "core",
                "ref_table": "customer",
                "ref_column": "id",
                "on_delete": None,
                "on_update": None,
            },
        ],
    }
    try:
        return dialect_core.BaseDialect().build_catalog(rows)
    except Exception:
        return None


def _types_from_catalog(catalog):
    """Take the dataclasses from the instances the component returned."""
    if catalog is None or isinstance(catalog, dict):
        return None
    try:
        nodes = field(catalog, "nodes")
        orders = None
        for node in nodes.values():
            if isinstance(node, dict):
                return None
            if field(node, "primary_key") is not None and field(node, "foreign_keys"):
                orders = node
        if orders is None:
            return None
        return types.SimpleNamespace(
            Manifest=type(catalog),
            Node=type(orders),
            Column=type(field(orders, "columns")[0]),
            KeyConstraint=type(field(orders, "primary_key")),
            ForeignKey=type(field(orders, "foreign_keys")[0]),
        )
    except Exception:
        return None


def _candidate_paths():
    roots = []
    try:
        here = Path(dialect_core.__file__).resolve()
        for parent in here.parents:
            if parent.name == "gen":
                roots.append(parent)
            roots.append(parent / "gen")
    except Exception:
        pass
    try:
        cwd = Path(os.getcwd()).resolve()
        roots.append(cwd / "gen")
        for parent in cwd.parents:
            roots.append(parent / "gen")
    except Exception:
        pass
    seen = set()
    for gen in roots:
        key = str(gen)
        if key in seen:
            continue
        seen.add(key)
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        package = base / "manifest_types" / "__init__.py"
        if flat.is_file():
            yield flat
        elif package.is_file():
            yield package


def _manifest_types():
    catalog = _sample_catalog()

    # 1. The module that defines the class of what the component returned.
    if catalog is not None and not isinstance(catalog, dict):
        module = sys.modules.get(type(catalog).__module__)
        if _has_types(module) and getattr(module, "Manifest", None) is type(catalog):
            return module

    # 2. The classes of the instances the component returned.
    derived = _types_from_catalog(catalog)
    if derived is not None:
        return derived

    # 3. A module the component already loaded.
    candidates = [sys.modules.get("manifest_types")]
    for value in list(vars(dialect_core).values()):
        if isinstance(value, types.ModuleType):
            candidates.append(value)
    for name, module in list(sys.modules.items()):
        if "manifest_types" in name or "manifest-types" in name:
            candidates.append(module)
    candidates.extend(list(sys.modules.values()))
    for module in candidates:
        if isinstance(module, types.ModuleType) and _has_types(module):
            return module

    # 4. Load it by file path, the way dependencies are loaded.
    for path in _candidate_paths():
        existing = sys.modules.get("manifest_types")
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and Path(existing_file).resolve() == path.resolve():
                return existing
        return load_module(str(path), "manifest_types")

    raise RuntimeError("manifest-types module could not be located")


CUSTOMER_ID = "entity.shop.customer"
ORDERS_ID = "entity.shop.orders"

EXPECTED_WITH_FK = (
    "CREATE TABLE core.orders (\n"
    "  id BIGINT GENERATED BY DEFAULT AS IDENTITY NOT NULL,\n"
    "  customer_id BIGINT NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0,\n"
    "  status VARCHAR(10),\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id),\n"
    "  CONSTRAINT ck_orders_status_values CHECK (status IN ('new')) NOT ENFORCED,\n"
    "  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) "
    "REFERENCES core.customer (id) ON DELETE CASCADE\n"
    ")"
)

EXPECTED_WITHOUT_FK = (
    "CREATE TABLE core.orders (\n"
    "  id BIGINT GENERATED BY DEFAULT AS IDENTITY NOT NULL,\n"
    "  customer_id BIGINT NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0,\n"
    "  status VARCHAR(10),\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id),\n"
    "  CONSTRAINT ck_orders_status_values CHECK (status IN ('new')) NOT ENFORCED\n"
    ")"
)

EXPECTED_COMMENT = "COMMENT ON TABLE core.orders IS 'Orders'"

MODES = {
    "pk_orders": "native",
    "fk_orders_customer": "native",
    "ck_orders_status_values": "informational",
}


@pytest.fixture()
def bound():
    mt = _manifest_types()

    customer = mt.Node(
        unique_id=CUSTOMER_ID,
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        columns=[mt.Column(name="id", type="bigint")],
        original_file_path="models/customer.yml",
    )

    orders = mt.Node(
        unique_id=ORDERS_ID,
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        description="Orders",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False, identity=True),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(10,2)", default="0"),
            mt.Column(name="status", type="string(10)", accepted_values=["new"]),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id=CUSTOMER_ID,
                referenced_columns=["id"],
                on_delete="cascade",
            )
        ],
        original_file_path="models/orders.yml",
    )

    new_metadata = getattr(mt, "new_metadata", None)
    metadata = new_metadata() if callable(new_metadata) else {}

    manifest = mt.Manifest(
        metadata=metadata,
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={CUSTOMER_ID: customer, ORDERS_ID: orders},
    )

    dialect = dialect_core.BaseDialect()
    dialect.bind(manifest)
    return dialect, orders


def test_create_table_first_statement_renders_constraints_in_order(bound):
    dialect, orders = bound
    statements = list(dialect.create_table(orders, dict(MODES)))
    assert len(statements) >= 2
    assert statements[0] == EXPECTED_WITH_FK


def test_create_table_second_statement_is_table_comment(bound):
    dialect, orders = bound
    statements = list(dialect.create_table(orders, dict(MODES)))
    assert len(statements) >= 2
    assert statements[1] == EXPECTED_COMMENT


def test_create_table_without_foreign_keys_omits_fk_item(bound):
    dialect, orders = bound
    statements = list(dialect.create_table(orders, dict(MODES), foreign_keys=False))
    assert len(statements) >= 1
    assert "fk_orders_customer" not in statements[0]
    assert "FOREIGN KEY" not in statements[0]
    assert statements[0] == EXPECTED_WITHOUT_FK