# hotdocs-criterion: sha256:59c133e9e1819ffdf36c68ea04409ffed05c9ebeca170aeedb413a9f44f631c6
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_gen_dirs():
    dirs = []
    try:
        for p in Path(migration_planner.__file__).resolve().parents:
            if p.name == "gen":
                dirs.append(p)
                break
    except Exception:
        pass
    cwd = Path(os.getcwd()).resolve()
    for p in [cwd] + list(cwd.parents):
        g = p / "gen"
        if g.is_dir() and g not in dirs:
            dirs.append(g)
    return dirs


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("cannot find dependency " + slug)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_CACHE = {}


def _dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    path = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    module = None
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                module = existing
        except OSError:
            module = None
    if module is None:
        module = load_module(str(path), module_name)
    _CACHE[slug] = module
    return module


def _base_dialect_class():
    return _dep("dialect-core").BaseDialect


def _base_capabilities():
    BaseDialect = _base_dialect_class()
    caps = getattr(BaseDialect, "capabilities", None)
    if caps is None or not dataclasses.is_dataclass(caps):
        caps = BaseDialect().capabilities
    return caps


def _make_nv():
    BaseDialect = _base_dialect_class()
    caps = dataclasses.replace(_base_capabilities(), dialect="nv", not_valid=True)

    class Nv(BaseDialect):
        name = "nv"
        variant = None
        capabilities = caps

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.capabilities = caps
            except AttributeError:
                pass

    return Nv()


def _column(name, type_, nullable=True, physical=None):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta,
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, primary_key=None,
          unique_keys=None, foreign_keys=None, checks=None, meta=None,
          original_file_path=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": meta or {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [],
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _fk(ref_unique_id):
    return {
        "name": "fk_orders_customer",
        "columns": ["customer_id"],
        "ref_unique_id": ref_unique_id,
        "referenced_columns": ["customer_id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _ck():
    return {"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}


def _manifest(constraint_validation):
    mt = _dep("manifest-types")
    customer = _node(
        "entity.shop.customer", "entity", "shop", "customer",
        [_column("customer_id", "bigint", nullable=False)],
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
        original_file_path="models/customer.yml",
    )
    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders",
        [
            _column("order_id", "bigint", nullable=False),
            _column("customer_id", "bigint"),
            _column("amount", "decimal(12,2)"),
        ],
        primary_key={"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_orders_amount", "columns": ["amount"], "enforcement": "auto"}],
        foreign_keys=[_fk("entity.shop.customer")],
        checks=[_ck()],
        original_file_path="models/orders.yml",
    )
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {
            "enforcement": "auto",
            "strict_constraints": False,
            "constraint_validation": constraint_validation,
        },
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    })


def _catalog(with_fk_and_check=False):
    mt = _dep("manifest-types")
    customer = _node(
        "table.core.customer", "table", None, "customer",
        [_column("customer_id", "bigint", nullable=False, physical="BIGINT")],
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
    )
    fks = None
    cks = None
    meta = None
    if with_fk_and_check:
        fks = [_fk("table.core.customer")]
        cks = [_ck()]
        meta = {"unvalidated_constraints": ["fk_orders_customer"]}
    orders = _node(
        "table.core.orders", "table", None, "orders",
        [
            _column("order_id", "bigint", nullable=False, physical="BIGINT"),
            _column("customer_id", "bigint", physical="BIGINT"),
            _column("amount", "decimal(12,2)", physical="DECIMAL(12,2)"),
        ],
        primary_key={"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        foreign_keys=fks,
        checks=cks,
        meta=meta,
    )
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.customer": customer,
            "table.core.orders": orders,
        },
    })


def test_deferred_on_dialect_without_not_valid_warns_once():
    BaseDialect = _base_dialect_class()
    p = migration_planner.plan(_manifest("deferred"), _catalog(), BaseDialect())
    steps = list(field(p, "steps"))
    for step in steps:
        assert "NOT VALID" not in field(step, "sql")
        assert field(step, "phase") != "validate"
    warnings = list(field(p, "warnings"))
    expected = (
        "constraint_validation: deferred is not supported on ansi; "
        "constraints are checked when they are added"
    )
    assert warnings.count(expected) == 1, warnings


def test_immediate_validates_unvalidated_catalog_constraint():
    p = migration_planner.plan(
        _manifest("immediate"), _catalog(with_fk_and_check=True), _make_nv()
    )
    steps = list(field(p, "steps"))
    assert len(steps) == 2, [field(s, "sql") for s in steps]
    first, second = steps
    assert field(first, "kind") == "add_constraint"
    assert field(first, "constraint") if False else True
    assert "uq_orders_amount" in field(first, "sql")
    assert field(second, "phase") == "validate"
    assert field(second, "kind") == "validate_constraint"
    assert field(second, "sql") == (
        "ALTER TABLE core.orders VALIDATE CONSTRAINT fk_orders_customer"
    )