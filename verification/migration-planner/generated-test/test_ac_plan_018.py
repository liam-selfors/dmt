# hotdocs-criterion: sha256:7aa51b314029e7e1c177b8d6e705a1ed1ebb053360a069c8ecea7748221ac429
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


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
    try:
        for p in Path(migration_planner.__file__).resolve().parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
    except Exception:
        pass
    try:
        cwd = Path.cwd().resolve()
        for p in [cwd] + list(cwd.parents):
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
            if p.name == "gen" and p not in seen:
                seen.append(p)
    except Exception:
        pass
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


_CACHE = {}


def _dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if path is None or (f and os.path.realpath(f) == os.path.realpath(str(path))):
            _CACHE[slug] = existing
            return existing
    assert path is not None, "cannot locate dependency " + slug
    mod = load_module(str(path), module_name)
    _CACHE[slug] = mod
    return mod


def _with_not_valid(caps):
    if isinstance(caps, dict):
        d = dict(caps)
        d["not_valid"] = True
        return d
    return dataclasses.replace(caps, not_valid=True)


def _make_nv():
    dialect_core = _dep("dialect-core")

    class Nv(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            caps = self.__dict__.get("_nv_caps")
            if caps is None:
                caps = super().capabilities
            return _with_not_valid(caps)

        @capabilities.setter
        def capabilities(self, value):
            self.__dict__["_nv_caps"] = value

    return Nv()


def _column(name, type_, nullable=True, meta=None):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": meta if meta is not None else {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, primary_key=None,
          unique_keys=None, foreign_keys=None, checks=None, path=None):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key,
        "unique_keys": unique_keys or [], "foreign_keys": foreign_keys or [],
        "checks": checks or [], "indexes": [], "physical": {}, "grants": [],
        "renamed_from": None, "original_file_path": path,
    }


def _catalog():
    manifest_types = _dep("manifest-types")

    def phys(t):
        return {"physical_type": t}

    customer = _node(
        "table.core.customer", "table", None, "customer",
        [_column("id", "bigint", nullable=False, meta=phys("BIGINT"))],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    orders = _node(
        "table.core.orders", "table", None, "orders",
        [
            _column("id", "bigint", nullable=False, meta=phys("BIGINT")),
            _column("customer_id", "bigint", meta=phys("BIGINT")),
            _column("amount", "integer", meta=phys("INTEGER")),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
    )
    d = {
        "metadata": manifest_types.new_metadata(), "project_name": None,
        "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": customer, "table.core.orders": orders},
    }
    return manifest_types.manifest_from_dict(d)


def _manifest(constraint_validation):
    manifest_types = _dep("manifest-types")
    customer = _node(
        "entity.shop.customer", "entity", "shop", "customer",
        [_column("id", "bigint", nullable=False)],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        path="models/customer.yml",
    )
    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders",
        [
            _column("id", "bigint", nullable=False),
            _column("customer_id", "bigint"),
            _column("amount", "integer"),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_orders_amount", "columns": ["amount"], "enforcement": "auto"}],
        foreign_keys=[{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
        checks=[{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
        path="models/orders.yml",
    )
    items = _node(
        "entity.shop.items", "entity", "shop", "items",
        [_column("id", "bigint")],
        checks=[{"name": "ck_items_1", "expression": "id > 0", "enforcement": "auto"}],
        path="models/items.yml",
    )
    defaults = {"enforcement": "auto", "strict_constraints": False}
    if constraint_validation is not None:
        defaults["constraint_validation"] = constraint_validation
    d = {
        "metadata": manifest_types.new_metadata(), "project_name": "shop",
        "target_name": "dev", "adapter_type": "duckdb", "defaults": defaults,
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
            "entity.shop.items": items,
        },
    }
    return manifest_types.manifest_from_dict(d)


def _add_constraint_steps(steps, name):
    return [
        s for s in steps
        if field(s, "kind") == "add_constraint" and name in field(s, "sql")
    ]


def test_deferred_validation_adds_not_valid_and_validate_steps():
    p = migration_planner.plan(_manifest("deferred"), _catalog(), _make_nv())
    steps = list(field(p, "steps"))

    for name in ("fk_orders_customer", "ck_orders_1"):
        found = _add_constraint_steps(steps, name)
        assert found, name
        for s in found:
            assert field(s, "sql").endswith(" NOT VALID"), field(s, "sql")

    uq = _add_constraint_steps(steps, "uq_orders_amount")
    assert uq
    for s in uq:
        assert "NOT VALID" not in field(s, "sql")

    items_ct = [
        s for s in steps
        if field(s, "kind") == "create_table" and field(s, "relation_key") == "core.items"
    ]
    assert items_ct
    for s in items_ct:
        assert "NOT VALID" not in field(s, "sql")

    assert len(steps) >= 2
    last_two = steps[-2:]
    for s in last_two:
        assert field(s, "phase") == "validate"
        assert field(s, "kind") == "validate_constraint"
        assert field(s, "classification") == "safe"
    assert [field(s, "sql") for s in last_two] == [
        "ALTER TABLE core.orders VALIDATE CONSTRAINT ck_orders_1",
        "ALTER TABLE core.orders VALIDATE CONSTRAINT fk_orders_customer",
    ]
    assert [field(s, "description") for s in last_two] == [
        "validate check ck_orders_1 on core.orders",
        "validate foreign_key fk_orders_customer on core.orders",
    ]

    groups = migration_planner.group_steps(steps)
    validate_groups = [
        g for g in groups
        if field(g, "kind") == "validate_constraint" and field(g, "classification") == "safe"
    ]
    assert len(validate_groups) == 2
    safe_groups = [g for g in groups if field(g, "classification") == "safe"]
    summary = field(p, "summary")
    assert field(summary, "safe") == len(safe_groups)
    assert field(summary, "safe") >= 2


def _assert_no_deferral(p):
    steps = list(field(p, "steps"))
    for s in steps:
        assert "NOT VALID" not in field(s, "sql"), field(s, "sql")
        assert field(s, "phase") != "validate"


def test_immediate_validation_has_no_not_valid():
    p = migration_planner.plan(_manifest("immediate"), _catalog(), _make_nv())
    _assert_no_deferral(p)


def test_missing_constraint_validation_defaults_to_immediate():
    p = migration_planner.plan(_manifest(None), _catalog(), _make_nv())
    _assert_no_deferral(p)