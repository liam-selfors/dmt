# hotdocs-criterion: sha256:61aeb169942c2186d4409316e05e61bec5d9f021c81cb89f6a0ad1756a4a719c
"""AC-DIFF-018 (R-DIFF-014): validate_constraint for unvalidated native
checks and foreign keys that the change set keeps."""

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_candidates():
    seen = []
    starts = []
    mod_file = getattr(diff_engine, "__file__", None)
    if mod_file:
        starts.append(Path(os.path.abspath(mod_file)))
        starts.append(Path(mod_file).resolve())
    starts.append(Path(os.path.abspath(__file__)))
    starts.append(Path(__file__).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in seen:
        seen.append(cwd_gen)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat.resolve()
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg.resolve()
    raise RuntimeError("cannot locate dependency " + slug)


_DEPS = {}


def _dep(slug):
    if slug in _DEPS:
        return _DEPS[slug]
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    module = None
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            module = existing
    if module is None:
        module = load_module(str(path), module_name)
    _DEPS[slug] = module
    return module


def manifest_types():
    return _dep("manifest-types")


def dialect_core():
    return _dep("dialect-core")


# ---------------------------------------------------------------- builders

def _column(name, nullable, catalog):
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


def _node(unique_id, name, columns, *, catalog, primary_key=None,
          foreign_keys=None, checks=None, meta=None):
    return {
        "unique_id": unique_id,
        "resource_type": "table" if catalog else "entity",
        "package": None if catalog else "shop",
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
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None if catalog else "models/" + name + ".yml",
    }


def _manifest_dict(nodes, *, catalog):
    return {
        "metadata": manifest_types().new_metadata(),
        "project_name": None if catalog else "shop",
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def _fk(ref_unique_id):
    return {
        "name": "fk_orders_customer",
        "columns": ["customer_id"],
        "ref_unique_id": ref_unique_id,
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def desired_manifest(check_expression="amount >= 0"):
    customer = _node(
        "entity.shop.customer", "customer",
        [_column("id", False, False)],
        catalog=False,
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    orders = _node(
        "entity.shop.orders", "orders",
        [_column("id", False, False), _column("customer_id", True, False),
         _column("amount", True, False)],
        catalog=False,
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[_fk("entity.shop.customer")],
        checks=[{"name": "ck_orders_1", "expression": check_expression,
                 "enforcement": "auto"}],
    )
    return manifest_types().manifest_from_dict(
        _manifest_dict([customer, orders], catalog=False))


def catalog_manifest(with_unvalidated=True):
    customer = _node(
        "table.core.customer", "customer",
        [_column("id", False, True)],
        catalog=True,
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    meta = {}
    if with_unvalidated:
        meta = {"unvalidated_constraints": ["fk_orders_customer", "CK_ORDERS_1"]}
    orders = _node(
        "table.core.orders", "orders",
        [_column("id", False, True), _column("customer_id", True, True),
         _column("amount", True, True)],
        catalog=True,
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[_fk("table.core.customer")],
        checks=[{"name": "CK_ORDERS_1", "expression": "amount >= 0",
                 "enforcement": "auto"}],
        meta=meta,
    )
    return manifest_types().manifest_from_dict(
        _manifest_dict([customer, orders], catalog=True))


def native_modes(fk_mode="native"):
    return {
        "entity.shop.orders": {
            "pk_orders": "native",
            "fk_orders_customer": fk_mode,
            "ck_orders_1": "native",
        },
        "entity.shop.customer": {"pk_customer": "native"},
    }


def make_dialect():
    dialect = dialect_core().BaseDialect()
    assert field(dialect.capabilities, "constraint_names") is True
    return dialect


def changes_of(change_set):
    return list(field(change_set, "changes"))


def validates(changes):
    return [c for c in changes if field(c, "kind") == "validate_constraint"]


# ------------------------------------------------------------------- tests

def test_unvalidated_native_fk_and_check_are_validated():
    manifest = desired_manifest()
    previous = desired_manifest()
    result = diff_engine.diff(
        manifest, catalog_manifest(), make_dialect(), native_modes(),
        previous=previous,
    )
    changes = changes_of(result)
    assert len(changes) == 2, changes
    assert all(field(c, "kind") == "validate_constraint" for c in changes), changes

    by_name = {field(c, "constraint"): c for c in changes}
    assert set(by_name) == {"fk_orders_customer", "ck_orders_1"}

    fk = by_name["fk_orders_customer"]
    assert field(fk, "constraint_kind") == "foreign_key"
    assert field(fk, "detail") == {"name": "fk_orders_customer"}
    assert field(fk, "message") == "validate foreign_key fk_orders_customer on core.orders"
    assert field(fk, "classification") == "safe"
    assert field(fk, "relation_key") == "core.orders"

    ck = by_name["ck_orders_1"]
    assert field(ck, "constraint_kind") == "check"
    assert field(ck, "detail") == {"name": "CK_ORDERS_1"}
    assert field(ck, "message") == "validate check CK_ORDERS_1 on core.orders"
    assert field(ck, "classification") == "safe"
    assert field(ck, "relation_key") == "core.orders"


def test_changed_check_is_dropped_and_added_not_validated():
    manifest = desired_manifest("amount > 0")
    previous = desired_manifest("amount >= 0")
    result = diff_engine.diff(
        manifest, catalog_manifest(), make_dialect(), native_modes(),
        previous=previous,
    )
    vals = validates(changes_of(result))
    assert [v for v in vals if field(v, "constraint") == "ck_orders_1"] == []
    fk_vals = [v for v in vals if field(v, "constraint") == "fk_orders_customer"]
    assert len(fk_vals) == 1, vals
    assert field(fk_vals[0], "detail") == {"name": "fk_orders_customer"}


def test_informational_fk_is_not_validated():
    manifest = desired_manifest()
    previous = desired_manifest()
    result = diff_engine.diff(
        manifest, catalog_manifest(), make_dialect(),
        native_modes(fk_mode="informational"), previous=previous,
    )
    vals = validates(changes_of(result))
    assert [v for v in vals if field(v, "constraint") == "fk_orders_customer"] == []


def test_catalog_without_unvalidated_key_has_no_changes():
    manifest = desired_manifest()
    previous = desired_manifest()
    result = diff_engine.diff(
        manifest, catalog_manifest(with_unvalidated=False), make_dialect(),
        native_modes(), previous=previous,
    )
    assert changes_of(result) == []