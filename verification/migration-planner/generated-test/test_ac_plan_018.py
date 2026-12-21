# hotdocs-criterion: sha256:ede41485e8ee2b797f15eefe9158c71e6062fb63e1ba35848b3f637329836208
import copy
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


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(migration_planner.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve() / "x")
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


_DEPS = {}


def _dep(slug):
    if slug in _DEPS:
        return _DEPS[slug]
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if path is None or (f and Path(f).resolve() == path.resolve()):
            _DEPS[slug] = existing
            return existing
    assert path is not None, "cannot locate dependency " + slug
    mod = load_module(str(path), module_name)
    _DEPS[slug] = mod
    return mod


def _with_not_valid(caps):
    if dataclasses.is_dataclass(caps) and not isinstance(caps, type):
        return dataclasses.replace(caps, not_valid=True)
    if isinstance(caps, dict):
        c = copy.deepcopy(caps)
        c["not_valid"] = True
        return c
    c = copy.copy(caps)
    setattr(c, "not_valid", True)
    return c


_NV_CLASS = []


def Nv():
    if not _NV_CLASS:
        Base = _dep("dialect-core").BaseDialect

        class _Nv(Base):
            @property
            def capabilities(self):
                raw = self.__dict__.get("_nv_raw_caps")
                if raw is None:
                    raw = super().capabilities
                cached = self.__dict__.get("_nv_caps")
                if cached is None or self.__dict__.get("_nv_caps_src") is not raw:
                    cached = _with_not_valid(raw)
                    self.__dict__["_nv_caps"] = cached
                    self.__dict__["_nv_caps_src"] = raw
                return cached

            @capabilities.setter
            def capabilities(self, value):
                self.__dict__["_nv_raw_caps"] = value

        _Nv.__name__ = "Nv"
        _Nv.__qualname__ = "Nv"
        _NV_CLASS.append(_Nv)
    return _NV_CLASS[0]()


def _column(name, type_, nullable=True, catalog=False):
    meta = {"physical_type": type_.upper()} if catalog else {}
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": meta, "renamed_from": None,
    }


def _node(unique_id, resource_type, name, columns, primary_key=None, unique_keys=None,
          foreign_keys=None, checks=None, catalog=False):
    return {
        "unique_id": unique_id, "resource_type": resource_type,
        "package": None if catalog else "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key,
        "unique_keys": unique_keys or [], "foreign_keys": foreign_keys or [],
        "checks": checks or [], "indexes": [], "physical": {}, "grants": [],
        "renamed_from": None,
        "original_file_path": None if catalog else "models/" + name + ".yml",
    }


def _key(name, columns):
    return {"name": name, "columns": columns, "enforcement": "auto"}


def _manifest(constraint_validation):
    mt = _dep("manifest-types")
    defaults = {"enforcement": "auto", "strict_constraints": False}
    if constraint_validation is not None:
        defaults["constraint_validation"] = constraint_validation
    customer = _node(
        "entity.shop.customer", "entity", "customer",
        [_column("id", "bigint", nullable=False)],
        primary_key=_key("pk_customer", ["id"]),
    )
    orders = _node(
        "entity.shop.orders", "entity", "orders",
        [_column("id", "bigint", nullable=False),
         _column("customer_id", "bigint"),
         _column("amount", "integer")],
        primary_key=_key("pk_orders", ["id"]),
        unique_keys=[_key("uq_orders_amount", ["amount"])],
        foreign_keys=[{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
        checks=[{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    items = _node(
        "entity.shop.items", "entity", "items",
        [_column("id", "bigint")],
        checks=[{"name": "ck_items_1", "expression": "id > 0", "enforcement": "auto"}],
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "postgres",
        "defaults": defaults,
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
            "entity.shop.items": items,
        },
    }
    return mt.manifest_from_dict(copy.deepcopy(d))


def _catalog():
    mt = _dep("manifest-types")
    customer = _node(
        "table.core.customer", "table", "customer",
        [_column("id", "bigint", nullable=False, catalog=True)],
        primary_key=_key("pk_customer", ["id"]), catalog=True,
    )
    orders = _node(
        "table.core.orders", "table", "orders",
        [_column("id", "bigint", nullable=False, catalog=True),
         _column("customer_id", "bigint", catalog=True),
         _column("amount", "integer", catalog=True)],
        primary_key=_key("pk_orders", ["id"]), catalog=True,
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": customer, "table.core.orders": orders},
    }
    return mt.manifest_from_dict(copy.deepcopy(d))


def _steps(p):
    return list(field(p, "steps"))


def test_deferred_validation_adds_not_valid_and_validate_steps():
    p = migration_planner.plan(_manifest("deferred"), _catalog(), Nv())
    steps = _steps(p)
    sqls = [field(s, "sql") for s in steps]

    fk_steps = [s for s in steps if field(s, "kind") == "add_constraint"
                and "ADD CONSTRAINT fk_orders_customer" in field(s, "sql")]
    ck_steps = [s for s in steps if field(s, "kind") == "add_constraint"
                and "ADD CONSTRAINT ck_orders_1" in field(s, "sql")]
    uq_steps = [s for s in steps if field(s, "kind") == "add_constraint"
                and "ADD CONSTRAINT uq_orders_amount" in field(s, "sql")]
    assert fk_steps, sqls
    assert ck_steps, sqls
    assert uq_steps, sqls
    for s in fk_steps + ck_steps:
        assert field(s, "sql").endswith(" NOT VALID"), field(s, "sql")
    for s in uq_steps:
        assert "NOT VALID" not in field(s, "sql")

    items_create = [s for s in steps if field(s, "kind") == "create_table"
                    and field(s, "relation_key") == "core.items"]
    assert items_create, sqls
    for s in items_create:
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
    validate_groups = [g for g in groups if field(g, "kind") == "validate_constraint"]
    assert len(validate_groups) == 2
    for g in validate_groups:
        assert field(g, "classification") == "safe"
    safe_groups = [g for g in groups if field(g, "classification") == "safe"]
    summary = field(p, "summary")
    assert field(summary, "safe") == len(safe_groups)
    assert field(summary, "safe") >= 2


def _assert_no_deferral(p):
    steps = _steps(p)
    assert steps
    for s in steps:
        assert "NOT VALID" not in field(s, "sql"), field(s, "sql")
        assert field(s, "phase") != "validate"


def test_immediate_validation_has_no_not_valid():
    p = migration_planner.plan(_manifest("immediate"), _catalog(), Nv())
    _assert_no_deferral(p)


def test_missing_constraint_validation_defaults_to_immediate():
    p = migration_planner.plan(_manifest(None), _catalog(), Nv())
    _assert_no_deferral(p)