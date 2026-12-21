# hotdocs-criterion: sha256:28c46b4a6cb3e99bc919fabd3e49e8ed918aa356b807f7b87160994daab576b1
import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    candidates = []
    repo_gen = Path(os.getcwd()).resolve() / "gen" / slug
    if repo_gen.is_dir():
        candidates.append(repo_gen)
    candidates.append(gen / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat, module_name
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg, module_name
    raise RuntimeError("dependency not found: " + slug)


def _manifest_types():
    path, module_name = _dependency_path("manifest-types")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _bound_dialect():
    mt = _manifest_types()
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        original_file_path="models/customer.yml",
    )
    fk = mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["id"],
        enforcement="native",
    )
    ck = mt.Check(name="ck_orders_1", expression="amount >= 0", enforcement="native")
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(10,2)", nullable=False),
        ],
        foreign_keys=[fk],
        checks=[ck],
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )
    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    return bound, orders, fk, ck


def test_add_constraint_not_valid_and_validate_constraint():
    dialect, orders, fk, ck = _bound_dialect()

    fk_sql = dialect.add_constraint(orders, "foreign_key", fk, "native", not_valid=True)
    ck_sql = dialect.add_constraint(orders, "check", ck, "native")
    validate_sql = dialect.validate_constraint(orders, "foreign_key", "fk_orders_customer")

    assert list(fk_sql) == [
        "ALTER TABLE core.orders ADD CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) "
        "REFERENCES core.customer (id) NOT VALID"
    ]
    assert list(ck_sql) == ["ALTER TABLE core.orders ADD CONSTRAINT ck_orders_1 CHECK (amount >= 0)"]
    assert list(validate_sql) == ["ALTER TABLE core.orders VALIDATE CONSTRAINT fk_orders_customer"]
    assert field(dialect.capabilities, "not_valid") is False


def test_build_catalog_records_unvalidated_constraints():
    dialect = dialect_core.BaseDialect()
    rows = {
        "tables": [
            {"table_schema": "core", "table_name": "orders", "comment": None},
            {"table_schema": "core", "table_name": "customer", "comment": None},
        ],
        "columns": [
            {"table_schema": "core", "table_name": "orders", "column_name": "id",
             "ordinal_position": 1, "data_type": "BIGINT", "is_nullable": "NO",
             "column_default": None, "comment": None, "is_identity": "NO"},
            {"table_schema": "core", "table_name": "orders", "column_name": "customer_id",
             "ordinal_position": 2, "data_type": "BIGINT", "is_nullable": "NO",
             "column_default": None, "comment": None, "is_identity": "NO"},
            {"table_schema": "core", "table_name": "orders", "column_name": "amount",
             "ordinal_position": 3, "data_type": "DECIMAL(10,2)", "is_nullable": "NO",
             "column_default": None, "comment": None, "is_identity": "NO"},
            {"table_schema": "core", "table_name": "customer", "column_name": "id",
             "ordinal_position": 1, "data_type": "BIGINT", "is_nullable": "NO",
             "column_default": None, "comment": None, "is_identity": "NO"},
        ],
        "foreign_keys": [
            {"table_schema": "core", "table_name": "orders",
             "constraint_name": "fk_orders_customer", "column_name": "customer_id",
             "ordinal_position": 1, "ref_schema": "core", "ref_table": "customer",
             "ref_column": "id", "on_delete": "NO ACTION", "on_update": "NO ACTION",
             "is_validated": False},
        ],
        "checks": [
            {"table_schema": "core", "table_name": "orders", "constraint_name": "ck_orders_2",
             "check_clause": "amount < 1000000", "is_validated": "NO"},
            {"table_schema": "core", "table_name": "orders", "constraint_name": "ck_orders_1",
             "check_clause": "amount >= 0", "is_validated": True},
            {"table_schema": "core", "table_name": "customer", "constraint_name": "ck_customer_1",
             "check_clause": "id > 0"},
        ],
    }

    catalog = dialect.build_catalog(rows)
    nodes = field(catalog, "nodes")

    orders = nodes["table.core.orders"]
    customer = nodes["table.core.customer"]

    orders_meta = field(orders, "meta")
    assert orders_meta["unvalidated_constraints"] == ["fk_orders_customer", "ck_orders_2"]

    customer_meta = field(customer, "meta")
    assert "unvalidated_constraints" not in customer_meta