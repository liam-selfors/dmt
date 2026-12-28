# hotdocs-criterion: sha256:f628f2bf16d8bd821201695d47b5a2a53afc879e6301b24c46e546fa8f65ea68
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


def _module_path(base, module_name):
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _candidate_gen_dirs():
    here = Path(migration_planner.__file__).resolve()
    out = []
    for p in here.parents:
        if p.name == "gen":
            out.append(p)
    for p in here.parents:
        g = p / "gen"
        if g.is_dir() and g not in out:
            out.append(g)
    cwd_gen = Path(os.getcwd()).resolve() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in out:
        out.append(cwd_gen)
    return out


_DEPS = {}


def _load_dep(slug):
    if slug in _DEPS:
        return _DEPS[slug]
    module_name = slug.replace("-", "_")
    path = None
    for g in _candidate_gen_dirs():
        path = _module_path(g / slug, module_name)
        if path is not None:
            break
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None or (existing_file and Path(existing_file).resolve() == path.resolve()):
            _DEPS[slug] = existing
            return existing
    assert path is not None, "cannot locate dependency " + slug
    module = load_module(str(path), module_name)
    _DEPS[slug] = module
    return module


_NV = []


def make_nv():
    if not _NV:
        dialect_core = _load_dep("dialect-core")
        BaseDialect = dialect_core.BaseDialect
        caps = dataclasses.replace(BaseDialect.capabilities, dialect="nv", not_valid=True)

        class Nv(BaseDialect):
            name = "nv"
            variant = None
            capabilities = caps

            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                try:
                    self.capabilities = caps
                except AttributeError:
                    pass

        _NV.append(Nv)
    return _NV[0]()


def col(name, type_):
    return {"name": name, "type": type_, "nullable": True, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def node(unique_id, resource_type, package, name, columns, primary_key=None,
         unique_keys=None, foreign_keys=None, checks=None, path=None):
    return {"unique_id": unique_id, "resource_type": resource_type, "package": package,
            "name": name, "database": None, "schema": "core", "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
            "columns": columns, "primary_key": primary_key,
            "unique_keys": unique_keys or [], "foreign_keys": foreign_keys or [],
            "checks": checks or [], "indexes": [], "physical": {}, "grants": [],
            "renamed_from": None, "original_file_path": path}


def key(name, cols):
    return {"name": name, "columns": cols, "enforcement": "native"}


def build_catalog():
    mt = _load_dep("manifest-types")
    nodes = {
        "table.core.customer": node("table.core.customer", "table", None, "customer",
                                    [col("id", "bigint")], primary_key=key("pk_customer", ["id"])),
        "table.core.orders": node("table.core.orders", "table", None, "orders",
                                  [col("id", "bigint"), col("customer_id", "bigint"),
                                   col("amount", "integer")],
                                  primary_key=key("pk_orders", ["id"])),
    }
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    })


def build_manifest(constraint_validation):
    mt = _load_dep("manifest-types")
    defaults = {"enforcement": "auto", "strict_constraints": False}
    if constraint_validation is not None:
        defaults["constraint_validation"] = constraint_validation
    nodes = {
        "entity.shop.customer": node("entity.shop.customer", "entity", "shop", "customer",
                                     [col("id", "bigint")],
                                     primary_key=key("pk_customer", ["id"]),
                                     path="models/customer.yml"),
        "entity.shop.orders": node(
            "entity.shop.orders", "entity", "shop", "orders",
            [col("id", "bigint"), col("customer_id", "bigint"), col("amount", "integer")],
            primary_key=key("pk_orders", ["id"]),
            unique_keys=[key("uq_orders_amount", ["amount"])],
            foreign_keys=[{"name": "fk_orders_customer", "columns": ["customer_id"],
                           "ref_unique_id": "entity.shop.customer",
                           "referenced_columns": ["id"], "on_delete": "no_action",
                           "on_update": "no_action", "cardinality": "many_to_one",
                           "optional": False, "enforcement": "native"}],
            checks=[{"name": "ck_orders_1", "expression": "amount >= 0",
                     "enforcement": "native"}],
            path="models/orders.yml"),
        "entity.shop.items": node(
            "entity.shop.items", "entity", "shop", "items", [col("id", "bigint")],
            checks=[{"name": "ck_items_1", "expression": "id > 0", "enforcement": "native"}],
            path="models/items.yml"),
    }
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": defaults,
        "nodes": nodes,
    })


def _add_constraint_steps(steps, name):
    return [s for s in steps
            if field(s, "kind") == "add_constraint" and name in field(s, "sql")]


def test_deferred_validation_adds_not_valid_and_validate_steps():
    p = migration_planner.plan(build_manifest("deferred"), build_catalog(), make_nv())
    steps = list(field(p, "steps"))
    assert steps

    for name in ("fk_orders_customer", "ck_orders_1"):
        found = _add_constraint_steps(steps, name)
        assert found, name
        for s in found:
            assert field(s, "sql").endswith(" NOT VALID"), field(s, "sql")

    uq = _add_constraint_steps(steps, "uq_orders_amount")
    assert uq
    for s in uq:
        assert "NOT VALID" not in field(s, "sql")

    items = [s for s in steps
             if field(s, "kind") == "create_table" and field(s, "relation_key") == "core.items"]
    assert items
    for s in items:
        assert "NOT VALID" not in field(s, "sql")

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

    summary = field(p, "summary")
    assert dict(summary) == {"additive": 2, "safe": 5, "destructive": 0}

    additive = {(field(s, "kind"), field(s, "relation_key"))
                for s in steps if field(s, "classification") == "additive"}
    assert additive == {("create_schema", "core"), ("create_table", "core.items")}


def test_immediate_or_absent_validation_has_no_not_valid():
    for cv in ("immediate", None):
        p = migration_planner.plan(build_manifest(cv), build_catalog(), make_nv())
        steps = list(field(p, "steps"))
        assert steps
        for s in steps:
            assert "NOT VALID" not in field(s, "sql"), (cv, field(s, "sql"))
            assert field(s, "phase") != "validate", cv