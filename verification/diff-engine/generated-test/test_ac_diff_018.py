# hotdocs-criterion: sha256:bfe39a5212c24750f4585840e15a635725eef7ebd9b4401dd7a4e36f3fe501ca
"""AC-DIFF-018: validate_constraint for unvalidated catalog constraints (R-DIFF-014)."""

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


def _dep_path(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _candidate_gens():
    seen = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            seen.append(p)
    for p in here.parents:
        seen.append(p / "gen")
    cwd = Path(os.getcwd()).resolve()
    seen.append(cwd / "gen")
    for p in cwd.parents:
        seen.append(p / "gen")
    for entry in sys.path:
        try:
            ep = Path(entry or ".").resolve()
        except Exception:
            continue
        if ep.name == "gen":
            seen.append(ep)
        seen.append(ep / "gen")
        for p in ep.parents:
            if p.name == "gen":
                seen.append(p)
    out = []
    for g in seen:
        if g not in out and g.is_dir():
            out.append(g)
    return out


_CACHE = {}


def _load_dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    path = None
    for gen in _candidate_gens():
        path = _dep_path(gen, slug)
        if path is not None:
            break
    assert path is not None, "cannot locate dependency " + slug
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            _CACHE[slug] = existing
            return existing
    mod = load_module(str(path), module_name)
    _CACHE[slug] = mod
    return mod


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _col(mt, name, nullable, catalog=False):
    meta = {"physical_type": "INTEGER"} if catalog else {}
    return mt.Column(name=name, type="integer", nullable=nullable, meta=meta)


def _orders_node(mt, catalog, check_expr="amount >= 0", unvalidated=True):
    if catalog:
        uid = "table.core.orders"
        rtype = "table"
        package = None
        ref = "table.core.customer"
        ck_name = "CK_ORDERS_1"
        meta = {"unvalidated_constraints": ["fk_orders_customer", "CK_ORDERS_1"]} if unvalidated else {}
        path = None
    else:
        uid = "entity.shop.orders"
        rtype = "entity"
        package = "shop"
        ref = "entity.shop.customer"
        ck_name = "ck_orders_1"
        meta = {}
        path = "models/orders.yml"
    return mt.Node(
        unique_id=uid,
        resource_type=rtype,
        package=package,
        name="orders",
        database=None,
        schema="core",
        meta=meta,
        columns=[
            _col(mt, "id", False, catalog),
            _col(mt, "customer_id", True, catalog),
            _col(mt, "amount", True, catalog),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id=ref,
                referenced_columns=["id"],
            )
        ],
        checks=[mt.Check(name=ck_name, expression=check_expr)],
        original_file_path=path,
    )


def _customer_node(mt, catalog):
    if catalog:
        uid, rtype, package, path = "table.core.customer", "table", None, None
    else:
        uid, rtype, package, path = "entity.shop.customer", "entity", "shop", "models/customer.yml"
    return mt.Node(
        unique_id=uid,
        resource_type=rtype,
        package=package,
        name="customer",
        database=None,
        schema="core",
        columns=[_col(mt, "id", False, catalog)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        original_file_path=path,
    )


def _manifest(check_expr="amount >= 0"):
    mt = _load_dep("manifest-types")
    orders = _orders_node(mt, False, check_expr=check_expr)
    customer = _customer_node(mt, False)
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


def _catalog(unvalidated=True):
    mt = _load_dep("manifest-types")
    orders = _orders_node(mt, True, unvalidated=unvalidated)
    customer = _customer_node(mt, True)
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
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


def _dialect():
    dc = _load_dep("dialect-core")
    d = dc.BaseDialect()
    assert field(d.capabilities, "constraint_names") is True
    return d


def _changes(cs):
    return list(field(cs, "changes"))


def _validates(changes):
    return [c for c in changes if field(c, "kind") == "validate_constraint"]


def _by_constraint(changes, name):
    return [c for c in changes if (field(c, "constraint") or "").lower() == name.lower()]


def test_unvalidated_constraints_are_validated():
    cs = diff_engine.diff(_manifest(), _catalog(), _dialect(), _modes(), previous=_manifest())
    changes = _changes(cs)
    assert len(changes) == 2, changes
    assert all(field(c, "kind") == "validate_constraint" for c in changes), changes

    fk = _by_constraint(changes, "fk_orders_customer")
    assert len(fk) == 1, changes
    fk = fk[0]
    assert field(fk, "constraint") == "fk_orders_customer"
    assert field(fk, "constraint_kind") == "foreign_key"
    assert field(fk, "detail") == {"name": "fk_orders_customer"}
    assert field(fk, "message") == "validate foreign_key fk_orders_customer on core.orders"
    assert field(fk, "classification") == "safe"

    ck = _by_constraint(changes, "ck_orders_1")
    assert len(ck) == 1, changes
    ck = ck[0]
    assert field(ck, "constraint") == "ck_orders_1"
    assert field(ck, "constraint_kind") == "check"
    assert field(ck, "detail") == {"name": "CK_ORDERS_1"}


def test_changed_check_is_not_validated():
    manifest = _manifest(check_expr="amount > 0")
    previous = _manifest(check_expr="amount >= 0")
    cs = diff_engine.diff(manifest, _catalog(), _dialect(), _modes(), previous=previous)
    validates = _validates(_changes(cs))
    assert _by_constraint(validates, "ck_orders_1") == [], validates
    fk = _by_constraint(validates, "fk_orders_customer")
    assert len(fk) == 1, validates


def test_informational_fk_is_not_validated():
    cs = diff_engine.diff(
        _manifest(), _catalog(), _dialect(), _modes(fk_mode="informational"), previous=_manifest()
    )
    validates = _validates(_changes(cs))
    assert _by_constraint(validates, "fk_orders_customer") == [], validates


def test_no_unvalidated_key_means_no_changes():
    cs = diff_engine.diff(
        _manifest(), _catalog(unvalidated=False), _dialect(), _modes(), previous=_manifest()
    )
    assert _changes(cs) == []