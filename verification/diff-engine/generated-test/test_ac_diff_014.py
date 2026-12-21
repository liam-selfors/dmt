# hotdocs-criterion: sha256:27b53987f309557d15c52b50d9822bc2ee86952b98c424072f185ba62c75d8a2
import dataclasses
import importlib.util
import sys
import types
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


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    roots = []
    here = Path(diff_engine.__file__).resolve()
    for parent in here.parents:
        if parent.name == "gen":
            roots.append(parent)
    roots.append(Path.cwd() / "gen")
    for parent in here.parents:
        roots.append(parent / "gen")
    seen = set()
    for root in roots:
        if root in seen:
            continue
        seen.add(root)
        base = root / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            yield flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            yield pkg


def _dependency(slug, required_attr):
    module_name = slug.replace("-", "_")
    # Prefer the copy the component under test already loaded, so classes are shared.
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    for value in vars(diff_engine).values():
        if isinstance(value, types.ModuleType) and hasattr(value, required_attr):
            if getattr(value, "__name__", "").split(".")[-1] == module_name:
                return value
    for path in _candidate_paths(slug):
        module = load_module(str(path), module_name)
        if hasattr(module, required_attr):
            return module
    raise AssertionError("could not locate dependency " + slug)


def _deps():
    mt = _dependency("manifest-types", "Manifest")
    dc = _dependency("dialect-core", "BaseDialect")
    return mt, dc


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _col(mt, name):
    return mt.Column(name=name, type="bigint", nullable=False, meta={})


def _catalog_col(mt, name):
    return mt.Column(
        name=name, type="bigint", nullable=False, meta={"physical_type": "BIGINT"}
    )


def _desired(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[_col(mt, "id")],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"], enforcement="native"),
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[_col(mt, "id"), _col(mt, "customer_id"), _col(mt, "region_id")],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
                enforcement="test",
            )
        ],
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


def _catalog(mt):
    customer = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        package=None,
        name="customer",
        schema="core",
        columns=[_catalog_col(mt, "id")],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"], enforcement="auto"),
        original_file_path=None,
    )
    region = mt.Node(
        unique_id="table.core.region",
        resource_type="table",
        package=None,
        name="region",
        schema="core",
        columns=[_catalog_col(mt, "id")],
        original_file_path=None,
    )
    orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        schema="core",
        columns=[
            _catalog_col(mt, "id"),
            _catalog_col(mt, "customer_id"),
            _catalog_col(mt, "region_id"),
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="orders_customer_id_fkey",
                columns=["customer_id"],
                ref_unique_id="table.core.customer",
                referenced_columns=["id"],
            ),
            mt.ForeignKey(
                name="stray_fk",
                columns=["region_id"],
                ref_unique_id="table.core.region",
                referenced_columns=["id"],
            ),
        ],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            customer.unique_id: customer,
            region.unique_id: region,
            orders.unique_id: orders,
        },
    )


def _modes():
    return {
        "entity.shop.customer": {"pk_customer": "native"},
        "entity.shop.orders": {"fk_orders_customer": "test"},
    }


def _dialect(dc, drop_constraint):
    dialect = dc.BaseDialect()
    # A fresh copy so the shared capabilities value is never mutated.
    dialect.capabilities = dataclasses.replace(
        dialect.capabilities, drop_constraint=drop_constraint
    )
    return dialect


def _changes_of_kind(change_set, kind):
    return [c for c in field(change_set, "changes") if field(c, "kind") == kind]


def _drop_names(change_set):
    return [
        field(field(c, "detail"), "name")
        for c in _changes_of_kind(change_set, "drop_constraint")
    ]


def test_ac_diff_014_test_mode_fk_kept_without_drop_constraint_capability():
    mt, dc = _deps()

    result = diff_engine.diff(_desired(mt), _catalog(mt), _dialect(dc, False), _modes())

    drops = _changes_of_kind(result, "drop_constraint")
    assert len(drops) == 1, [field(c, "message") for c in drops]
    assert _drop_names(result) == ["stray_fk"]
    assert _changes_of_kind(result, "add_constraint") == []

    result_true = diff_engine.diff(
        _desired(mt), _catalog(mt), _dialect(dc, True), _modes()
    )
    names = set(_drop_names(result_true))
    assert "orders_customer_id_fkey" in names
    assert "stray_fk" in names