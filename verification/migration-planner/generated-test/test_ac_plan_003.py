# hotdocs-criterion: sha256:bf1f059983449c70975a76083ce3676ec9785a8d08fab64c44a5dabb1aee2b56
import importlib.util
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


def find_gen():
    candidates = []
    try:
        candidates.extend(Path(migration_planner.__file__).resolve().parents)
    except Exception:
        pass
    cwd = Path.cwd().resolve()
    candidates.append(cwd)
    candidates.extend(cwd.parents)
    for p in candidates:
        if p.name == "gen" and (p / "manifest-types").is_dir():
            return p
        if (p / "gen" / "manifest-types").is_dir():
            return p / "gen"
    for p in candidates:
        if p.name == "gen":
            return p
    return None


def load_dependency(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def column(name, type_text, physical=None):
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": ({"physical_type": physical} if physical else {}),
        "renamed_from": None,
    }


def foreign_key(name, cols, ref, ref_cols):
    return {
        "name": name,
        "columns": list(cols),
        "ref_unique_id": ref,
        "referenced_columns": list(ref_cols),
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def node(unique_id, resource_type, package, name, columns, foreign_keys=None, path=None):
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
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path,
    }


def manifest_dict(mt, project_name, nodes):
    return {
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def step_sql(step):
    sql = field(step, "sql")
    if isinstance(sql, (list, tuple)):
        return "\n".join(sql)
    return sql or ""


def test_ac_plan_003_phase_order():
    gen = find_gen()
    assert gen is not None, "could not locate the gen directory"
    mt = load_dependency(gen, "manifest-types")
    dc = load_dependency(gen, "dialect-core")

    desired = mt.manifest_from_dict(manifest_dict(mt, "shop", [
        node("entity.shop.orders", "entity", "shop", "orders",
             [column("id", "bigint"), column("note", "string")],
             [foreign_key("fk_orders_customer", ["id"], "entity.shop.customer", ["id"])],
             "models/orders.yml"),
        node("entity.shop.customer", "entity", "shop", "customer",
             [column("id", "bigint")], [], "models/customer.yml"),
    ]))

    catalog = mt.manifest_from_dict(manifest_dict(mt, None, [
        node("table.core.orders", "table", None, "orders",
             [column("id", "bigint", "BIGINT"), column("legacy", "string", "VARCHAR")],
             [foreign_key("fk_old", ["id"], "table.core.old", ["id"])]),
        node("table.core.old", "table", None, "old",
             [column("id", "bigint", "BIGINT")]),
    ]))

    previous = mt.manifest_from_dict(manifest_dict(mt, "shop", [
        node("entity.shop.orders", "entity", "shop", "orders",
             [column("id", "bigint"), column("legacy", "string")],
             [foreign_key("fk_old", ["id"], "entity.shop.old", ["id"])],
             "models/orders.yml"),
        node("entity.shop.old", "entity", "shop", "old",
             [column("id", "bigint")], [], "models/old.yml"),
    ]))

    dialect = dc.BaseDialect()
    p = migration_planner.plan(desired, catalog, dialect, previous=previous,
                               repo_root=str(gen.parent))

    steps = list(field(p, "steps"))
    phases = [field(s, "phase") for s in steps]
    assert phases == [
        "create_schema",
        "drop_constraint",
        "create_table",
        "alter_column",
        "add_constraint",
        "drop",
        "drop",
    ], phases

    assert [field(s, "index") for s in steps] == list(range(1, 8))

    reason_kinds = []
    for s in steps:
        reasons = list(field(s, "reasons"))
        reason_kinds.append([field(r, "kind") for r in reasons])
    assert reason_kinds == [
        [],
        ["drop_constraint"],
        ["create_table"],
        ["add_column"],
        ["add_constraint"],
        ["drop_column"],
        ["drop_table"],
    ], reason_kinds

    assert "CREATE SCHEMA IF NOT EXISTS core" in step_sql(steps[0])
    assert "DROP CONSTRAINT fk_old" in step_sql(steps[1])
    assert "CREATE TABLE core.customer" in step_sql(steps[2])
    assert "ADD COLUMN note" in step_sql(steps[3])
    assert "ADD CONSTRAINT fk_orders_customer" in step_sql(steps[4])
    assert "DROP COLUMN legacy" in step_sql(steps[5])
    assert "DROP TABLE core.old" in step_sql(steps[6])

    assert field(steps[2], "relation_key") == "core.customer"
    assert field(steps[3], "relation_key") == "core.orders"
    assert field(steps[5], "relation_key") == "core.orders"
    assert field(steps[6], "relation_key") == "core.old"

    assert field(p, "has_destructive") is True
    summary = field(p, "summary")
    assert field(summary, "additive") == 3
    assert field(summary, "safe") == 1
    assert field(summary, "destructive") == 2