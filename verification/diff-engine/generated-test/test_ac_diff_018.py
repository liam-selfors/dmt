# hotdocs-criterion: sha256:08c54b5dde96026832ac6ca1551f74ec6dd192bd63b4c266c08777842af800a7
"""AC-DIFF-018 (covers R-DIFF-014): validate_constraint for unvalidated
catalog checks and foreign keys that the change set keeps."""

import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_CACHE = {}


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    paths = []
    for parent in Path(diff_engine.__file__).resolve().parents:
        if parent.name == "gen":
            base = parent / slug
            paths.append(base / (module_name + ".py"))
            paths.append(base / module_name / "__init__.py")
            # tool root copy as well
            tbase = parent.parent / "gen" / slug
            paths.append(tbase / (module_name + ".py"))
            paths.append(tbase / module_name / "__init__.py")
    return paths


def _dependency(slug, required_attr):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    # Prefer the copy diff_engine already loaded, so classes are shared.
    candidate = getattr(diff_engine, module_name, None)
    if candidate is not None and hasattr(candidate, required_attr):
        _CACHE[slug] = candidate
        return candidate
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        _CACHE[slug] = existing
        return existing
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if not f or not hasattr(mod, required_attr):
            continue
        p = Path(f)
        if p.stem == module_name or (p.name == "__init__.py" and p.parent.name == module_name):
            _CACHE[slug] = mod
            return mod
    for path in _candidate_paths(slug):
        if path.is_file():
            mod = load_module(str(path), module_name)
            _CACHE[slug] = mod
            return mod
    raise RuntimeError("cannot locate dependency " + slug)


def mt():
    return _dependency("manifest-types", "Manifest")


def dc():
    return _dependency("dialect-core", "BaseDialect")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dialect():
    BaseDialect = dc().BaseDialect

    class FakeDuckdbDialect(BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capabilities = dataclasses.replace(
                BaseDialect.capabilities if dataclasses.is_dataclass(
                    getattr(BaseDialect, "capabilities", None)
                ) else BaseDialect().capabilities,
                dialect="duckdb",
                constraint_names=True,
            )

    return FakeDuckdbDialect()


def _columns(names):
    return [mt().Column(name=n, type="integer") for n in names]


def _entity_customer():
    m = mt()
    return m.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=_columns(["id"]),
        primary_key=m.KeyConstraint(name="pk_customer", columns=["id"]),
        original_file_path="models/customer.yml",
    )


def _entity_orders(check_expr):
    m = mt()
    return m.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=_columns(["id", "customer_id", "amount"]),
        primary_key=m.KeyConstraint(name="pk_orders", columns=["id"]),
        foreign_keys=[
            m.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
            )
        ],
        checks=[m.Check(name="ck_orders_1", expression=check_expr)],
        original_file_path="models/orders.yml",
    )


def _manifest(check_expr="amount >= 0"):
    m = mt()
    customer = _entity_customer()
    orders = _entity_orders(check_expr)
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


def _catalog(with_unvalidated=True):
    m = mt()
    customer = m.Node(
        unique_id="table.core.customer",
        resource_type="table",
        package=None,
        name="customer",
        schema="core",
        columns=_columns(["id"]),
        primary_key=m.KeyConstraint(name="pk_customer", columns=["id"]),
        original_file_path=None,
    )
    meta = {}
    if with_unvalidated:
        meta["unvalidated_constraints"] = ["fk_orders_customer", "CK_ORDERS_1"]
    orders = m.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        schema="core",
        meta=meta,
        columns=_columns(["id", "customer_id", "amount"]),
        primary_key=m.KeyConstraint(name="pk_orders", columns=["id"]),
        foreign_keys=[
            m.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="table.core.customer",
                referenced_columns=["id"],
            )
        ],
        checks=[m.Check(name="CK_ORDERS_1", expression="amount >= 0")],
        original_file_path=None,
    )
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


def _modes(fk_mode="native"):
    return {
        "entity.shop.orders": {
            "pk_orders": "native",
            "fk_orders_customer": fk_mode,
            "ck_orders_1": "native",
        },
        "entity.shop.customer": {"pk_customer": "native"},
    }


def _changes(result):
    return list(field(result, "changes"))


def _validates(changes):
    return [c for c in changes if field(c, "kind") == "validate_constraint"]


def _validate_for(changes, name):
    return [c for c in _validates(changes) if field(c, "constraint") == name]


def _detail_name(change):
    detail = field(change, "detail")
    if isinstance(detail, dict):
        return detail.get("name")
    return getattr(detail, "name", None)


def test_validate_constraint_for_unvalidated_fk_and_check():
    manifest = _manifest()
    result = diff_engine.diff(
        manifest, _catalog(), _dialect(), _modes(), previous=manifest
    )
    changes = _changes(result)
    assert len(changes) == 2, changes

    # R-DIFF-012 order: same relation key and kind, then constraint name.
    ck, fk = changes

    assert field(ck, "kind") == "validate_constraint"
    assert field(ck, "unique_id") == "entity.shop.orders"
    assert field(ck, "relation_key") == "core.orders"
    assert field(ck, "classification") == "safe"
    assert field(ck, "column") is None
    assert field(ck, "constraint") == "ck_orders_1"
    assert field(ck, "constraint_kind") == "check"
    assert dict(field(ck, "detail")) == {"name": "CK_ORDERS_1"}
    assert field(ck, "message") == "validate check CK_ORDERS_1 on core.orders"

    assert field(fk, "kind") == "validate_constraint"
    assert field(fk, "unique_id") == "entity.shop.orders"
    assert field(fk, "relation_key") == "core.orders"
    assert field(fk, "classification") == "safe"
    assert field(fk, "column") is None
    assert field(fk, "constraint") == "fk_orders_customer"
    assert field(fk, "constraint_kind") == "foreign_key"
    assert dict(field(fk, "detail")) == {"name": "fk_orders_customer"}
    assert field(fk, "message") == "validate foreign_key fk_orders_customer on core.orders"


def test_changed_check_is_not_validated_but_fk_is():
    manifest = _manifest("amount > 0")
    previous = _manifest("amount >= 0")
    result = diff_engine.diff(
        manifest, _catalog(), _dialect(), _modes(), previous=previous
    )
    changes = _changes(result)
    assert _validate_for(changes, "ck_orders_1") == [], changes
    assert all(
        str(_detail_name(c)).lower() != "ck_orders_1" for c in _validates(changes)
    ), changes
    fk = _validate_for(changes, "fk_orders_customer")
    assert len(fk) == 1, changes


def test_informational_fk_is_not_validated():
    manifest = _manifest()
    result = diff_engine.diff(
        manifest,
        _catalog(),
        _dialect(),
        _modes(fk_mode="informational"),
        previous=manifest,
    )
    changes = _changes(result)
    assert _validate_for(changes, "fk_orders_customer") == [], changes


def test_catalog_without_unvalidated_key_has_no_changes():
    manifest = _manifest()
    result = diff_engine.diff(
        manifest,
        _catalog(with_unvalidated=False),
        _dialect(),
        _modes(),
        previous=manifest,
    )
    assert _changes(result) == []