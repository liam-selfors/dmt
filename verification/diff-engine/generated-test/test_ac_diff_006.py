# hotdocs-criterion: sha256:71d2c046dd36d68f9306ba56c41aedede02442a5559b164046864da0dde7cb2d
import importlib.util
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


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, physical=None, nullable=True):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": meta, "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, primary_key=None,
          unique_keys=None, foreign_keys=None, original_file_path=None):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key,
        "unique_keys": unique_keys or [], "foreign_keys": foreign_keys or [],
        "checks": [], "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _fk(name, columns, ref_unique_id, referenced_columns, enforcement="auto"):
    return {
        "name": name, "columns": columns, "ref_unique_id": ref_unique_id,
        "referenced_columns": referenced_columns, "on_delete": "no_action",
        "on_update": "no_action", "cardinality": "many_to_one", "optional": False,
        "enforcement": enforcement,
    }


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def _desired(mt):
    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders",
        [_column("id", "bigint", nullable=False), _column("ref", "string"),
         _column("customer_id", "bigint")],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "native"},
        unique_keys=[{"name": "uq_orders_ref", "columns": ["ref"],
                      "enforcement": "informational"}],
        foreign_keys=[_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer",
                          ["id"], enforcement="native")],
        original_file_path="models/orders.yml",
    )
    customer = _node(
        "entity.shop.customer", "entity", "shop", "customer",
        [_column("id", "bigint", nullable=False)],
        original_file_path="models/customer.yml",
    )
    return _manifest(mt, "shop", [orders, customer])


def _catalog(mt, ref_table):
    orders = _node(
        "table.core.orders", "table", None, "orders",
        [_column("id", "bigint", "BIGINT", nullable=False),
         _column("ref", "string", "VARCHAR"),
         _column("customer_id", "bigint", "BIGINT")],
        primary_key={"name": "orders_id_pkey", "columns": ["ID"], "enforcement": "auto"},
        unique_keys=[{"name": "orders_ref_key", "columns": ["ref"], "enforcement": "auto"}],
        foreign_keys=[_fk("x_fk", ["customer_id"], "table.core." + ref_table, ["id"])],
    )
    customer = _node(
        "table.core.customer", "table", None, "customer",
        [_column("id", "bigint", "BIGINT", nullable=False)],
    )
    nodes = [orders, customer]
    if ref_table != "customer":
        nodes.append(_node(
            "table.core." + ref_table, "table", None, ref_table,
            [_column("id", "bigint", "BIGINT", nullable=False)],
        ))
    return _manifest(mt, None, nodes)


MODES = {
    "entity.shop.orders": {"pk_orders": "native", "uq_orders_ref": "informational",
                           "fk_orders_customer": "native"},
    "entity.shop.customer": {},
}

CONSTRAINT_KINDS = ("add_constraint", "drop_constraint")


def _constraint_changes(change_set):
    return [c for c in field(change_set, "changes")
            if field(c, "kind") in CONSTRAINT_KINDS]


def test_ac_diff_006_structural_constraint_matching():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    dialect = dc.BaseDialect()

    desired = _desired(mt)
    catalog = _catalog(mt, "customer")
    result = diff_engine.diff(desired, catalog, dialect, MODES)
    assert _constraint_changes(result) == []

    desired2 = _desired(mt)
    catalog2 = _catalog(mt, "client")
    result2 = diff_engine.diff(desired2, catalog2, dialect, MODES)
    changes = _constraint_changes(result2)

    adds = [c for c in changes
            if field(c, "kind") == "add_constraint"
            and field(c, "constraint") == "fk_orders_customer"]
    assert len(adds) == 1, changes
    assert field(adds[0], "detail")["mode"] == "native"

    drops = [c for c in changes
             if field(c, "kind") == "drop_constraint"
             and field(c, "detail").get("name") == "x_fk"]
    assert len(drops) == 1, changes

    others = [c for c in changes if c not in adds and c not in drops]
    assert others == [], others