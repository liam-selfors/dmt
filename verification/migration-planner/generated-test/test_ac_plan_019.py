# hotdocs-criterion: sha256:7c6f4197ec7f65ddd05865f499abf043853ea2c1f3319046626e8e962d9f6faf
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_dirs(slug):
    seen = []
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            seen.append(p / slug)
        seen.append(p / "gen" / slug)
    for p in [Path.cwd().resolve()] + list(Path.cwd().resolve().parents):
        seen.append(p / "gen" / slug)
    for p in [Path(__file__).resolve()] + list(Path(__file__).resolve().parents):
        seen.append(p / "gen" / slug)
    return seen


def _dep(slug):
    module_name = slug.replace("-", "_")
    path = None
    for base in _candidate_dirs(slug):
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            path = flat
            break
        if pkg.is_file():
            path = pkg
            break
    existing = sys.modules.get(module_name)
    if path is None:
        assert existing is not None, "cannot locate dependency " + slug
        return existing
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), module_name)


WARNING = (
    "constraint_validation: deferred is not supported on ansi; "
    "constraints are checked when they are added"
)


def _deps():
    return _dep("manifest-types"), _dep("dialect-core")


def _nv(dc):
    d = dc.BaseDialect()
    d.capabilities = dataclasses.replace(d.capabilities, not_valid=True)
    return d


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _col(mt, name, typ, physical=None):
    meta = {"physical_type": physical} if physical else {}
    return mt.Column(name=name, type=typ, nullable=False, meta=meta)


def _customer(mt, catalog):
    if catalog:
        return mt.Node(
            unique_id="table.core.customer", resource_type="table", package=None,
            name="customer", schema="core",
            columns=[_col(mt, "customer_id", "bigint", "BIGINT")],
            primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"]),
            original_file_path=None,
        )
    return mt.Node(
        unique_id="entity.shop.customer", resource_type="entity", package="shop",
        name="customer", schema="core", columns=[_col(mt, "customer_id", "bigint")],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"]),
        original_file_path="models/customer.yml",
    )


def _orders_columns(mt, catalog):
    if catalog:
        return [
            _col(mt, "order_id", "bigint", "BIGINT"),
            _col(mt, "customer_id", "bigint", "BIGINT"),
            _col(mt, "amount", "decimal(12,2)", "DECIMAL(12,2)"),
        ]
    return [
        _col(mt, "order_id", "bigint"),
        _col(mt, "customer_id", "bigint"),
        _col(mt, "amount", "decimal(12,2)"),
    ]


def _fk(mt, ref):
    return mt.ForeignKey(
        name="fk_orders_customer", columns=["customer_id"],
        ref_unique_id=ref, referenced_columns=["customer_id"],
    )


def _ck(mt):
    return mt.Check(name="ck_orders_1", expression="amount >= 0")


def _manifest(mt, validation):
    orders = mt.Node(
        unique_id="entity.shop.orders", resource_type="entity", package="shop",
        name="orders", schema="core", columns=_orders_columns(mt, False),
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["order_id"]),
        unique_keys=[mt.KeyConstraint(name="uq_orders_amount", columns=["amount"])],
        foreign_keys=[_fk(mt, "entity.shop.customer")],
        checks=[_ck(mt)],
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=_metadata(), project_name="shop", target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False,
                  "constraint_validation": validation},
        nodes={"entity.shop.customer": _customer(mt, False), "entity.shop.orders": orders},
    )


def _catalog(mt, with_fk_ck):
    orders = mt.Node(
        unique_id="table.core.orders", resource_type="table", package=None,
        name="orders", schema="core", columns=_orders_columns(mt, True),
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["order_id"]),
        original_file_path=None,
    )
    if with_fk_ck:
        orders.foreign_keys = [_fk(mt, "table.core.customer")]
        orders.checks = [_ck(mt)]
        orders.meta = {"unvalidated_constraints": ["fk_orders_customer"]}
    return mt.Manifest(
        metadata=_metadata(), project_name=None, target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.customer": _customer(mt, True), "table.core.orders": orders},
    )


def test_deferred_without_not_valid_warns_once_and_renders_as_usual():
    mt, dc = _deps()
    p = migration_planner.plan(_manifest(mt, "deferred"), _catalog(mt, False), dc.BaseDialect())
    steps = list(field(p, "steps"))
    for s in steps:
        assert "NOT VALID" not in field(s, "sql")
        assert field(s, "phase") != "validate"
    warnings = list(field(p, "warnings"))
    assert warnings.count(WARNING) == 1, warnings


def test_immediate_validates_unvalidated_catalog_constraint():
    mt, dc = _deps()
    p = migration_planner.plan(_manifest(mt, "immediate"), _catalog(mt, True), _nv(dc))
    steps = list(field(p, "steps"))
    assert len(steps) == 2, [(field(s, "kind"), field(s, "sql")) for s in steps]
    first, second = steps
    assert field(first, "kind") == "add_constraint"
    assert "uq_orders_amount" in field(first, "sql")
    assert field(second, "phase") == "validate"
    assert field(second, "kind") == "validate_constraint"
    assert field(second, "sql") == "ALTER TABLE core.orders VALIDATE CONSTRAINT fk_orders_customer"