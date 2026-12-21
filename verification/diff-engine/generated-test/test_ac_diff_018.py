# hotdocs-criterion: sha256:84638fc4739dfb2c58d43e2005442c0c45bb3674c05b8df3ea74a40e26aeecc4
"""AC-DIFF-018: validate_constraint for unvalidated native checks and foreign keys (R-DIFF-014)."""

import copy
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


def _diff_engine_paths():
    paths = []
    f = getattr(diff_engine, "__file__", None)
    if f:
        paths.append(Path(f).resolve())
    for p in list(getattr(diff_engine, "__path__", None) or []):
        try:
            paths.append(Path(p).resolve())
        except OSError:
            pass
    return paths


def _candidate_gen_dirs():
    seen = []
    for start in _diff_engine_paths():
        for parent in [start] + list(start.parents):
            if parent.name == "gen" and parent not in seen:
                seen.append(parent)
        for parent in [start] + list(start.parents):
            g = parent / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    cwd_gen = Path(os.getcwd()).resolve() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in seen:
        seen.append(cwd_gen)
    return seen


_LOADED = {}


def _dependency(slug, required_attr):
    if slug in _LOADED:
        return _LOADED[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        _LOADED[slug] = existing
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            module = load_module(str(path), module_name)
            _LOADED[slug] = module
            return module
    raise RuntimeError("cannot locate dependency " + slug)


def _mt():
    return _dependency("manifest-types", "manifest_from_dict")


def _dc():
    return _dependency("dialect-core", "BaseDialect")


def _column(name, nullable, catalog=False):
    return {
        "name": name,
        "type": "integer",
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {"physical_type": "INTEGER"} if catalog else {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, primary_key,
          foreign_keys, checks, meta, original_file_path):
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
        "meta": meta,
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": checks,
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest_dict(project_name, nodes):
    return {
        "metadata": _mt().new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def _desired_dict(check_expression="amount >= 0"):
    customer = _node(
        "entity.shop.customer", "entity", "shop", "customer",
        [_column("id", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [], [], {}, "models/customer.yml",
    )
    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders",
        [_column("id", False), _column("customer_id", True), _column("amount", True)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [{
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
        [{"name": "ck_orders_1", "expression": check_expression, "enforcement": "auto"}],
        {}, "models/orders.yml",
    )
    return _manifest_dict("shop", [customer, orders])


def _catalog_dict(with_unvalidated=True):
    customer = _node(
        "table.core.customer", "table", None, "customer",
        [_column("id", False, catalog=True)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [], [], {}, None,
    )
    orders_meta = {}
    if with_unvalidated:
        orders_meta["unvalidated_constraints"] = ["fk_orders_customer", "CK_ORDERS_1"]
    orders = _node(
        "table.core.orders", "table", None, "orders",
        [_column("id", False, catalog=True), _column("customer_id", True, catalog=True),
         _column("amount", True, catalog=True)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [{
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "ref_unique_id": "table.core.customer",
            "referenced_columns": ["id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
        [{"name": "CK_ORDERS_1", "expression": "amount >= 0", "enforcement": "auto"}],
        orders_meta, None,
    )
    return _manifest_dict(None, [customer, orders])


def _modes(fk_mode="native"):
    return {
        "entity.shop.orders": {
            "pk_orders": "native",
            "fk_orders_customer": fk_mode,
            "ck_orders_1": "native",
        },
        "entity.shop.customer": {"pk_customer": "native"},
    }


def _dialect():
    d = _dc().BaseDialect()
    assert field(d.capabilities, "constraint_names") is True
    return d


def _run(desired_dict, previous_dict, catalog_dict, modes):
    mt = _mt()
    manifest = mt.manifest_from_dict(copy.deepcopy(desired_dict))
    previous = mt.manifest_from_dict(copy.deepcopy(previous_dict))
    catalog = mt.manifest_from_dict(copy.deepcopy(catalog_dict))
    result = diff_engine.diff(manifest, catalog, _dialect(), modes, previous=previous)
    return list(field(result, "changes"))


def _validates(changes):
    return [c for c in changes if field(c, "kind") == "validate_constraint"]


def _validates_for(changes, name):
    return [c for c in _validates(changes)
            if (field(c, "constraint") or "").lower() == name.lower()]


def _detail_name(change):
    detail = field(change, "detail") or {}
    return str(dict(detail).get("name", "")).lower()


def test_unvalidated_native_constraints_are_validated():
    desired = _desired_dict()
    changes = _run(desired, desired, _catalog_dict(), _modes())

    assert len(changes) == 2, [(field(c, "kind"), field(c, "constraint")) for c in changes]
    assert all(field(c, "kind") == "validate_constraint" for c in changes)

    by_constraint = {field(c, "constraint"): c for c in changes}
    assert set(by_constraint) == {"fk_orders_customer", "ck_orders_1"}

    fk = by_constraint["fk_orders_customer"]
    assert field(fk, "classification") == "safe"
    assert field(fk, "constraint_kind") == "foreign_key"
    assert dict(field(fk, "detail")) == {"name": "fk_orders_customer"}
    assert field(fk, "message") == "validate foreign_key fk_orders_customer on core.orders"
    assert field(fk, "relation_key") == "core.orders"

    ck = by_constraint["ck_orders_1"]
    assert field(ck, "classification") == "safe"
    assert field(ck, "constraint_kind") == "check"
    assert dict(field(ck, "detail")) == {"name": "CK_ORDERS_1"}
    assert field(ck, "message") == "validate check CK_ORDERS_1 on core.orders"
    assert field(ck, "relation_key") == "core.orders"


def test_dropped_and_readded_check_is_not_validated():
    desired = _desired_dict(check_expression="amount > 0")
    previous = _desired_dict(check_expression="amount >= 0")
    changes = _run(desired, previous, _catalog_dict(), _modes())

    assert _validates_for(changes, "ck_orders_1") == []
    assert not any(_detail_name(c) == "ck_orders_1" for c in _validates(changes))
    fk = _validates_for(changes, "fk_orders_customer")
    assert len(fk) == 1
    assert field(fk[0], "constraint_kind") == "foreign_key"
    assert dict(field(fk[0], "detail")) == {"name": "fk_orders_customer"}


def test_informational_foreign_key_is_not_validated():
    desired = _desired_dict()
    changes = _run(desired, desired, _catalog_dict(), _modes(fk_mode="informational"))

    assert _validates_for(changes, "fk_orders_customer") == []
    assert not any(_detail_name(c) == "fk_orders_customer" for c in _validates(changes))


def test_catalog_without_unvalidated_key_has_no_changes():
    desired = _desired_dict()
    changes = _run(desired, desired, _catalog_dict(with_unvalidated=False), _modes())

    assert changes == [], [(field(c, "kind"), field(c, "constraint")) for c in changes]