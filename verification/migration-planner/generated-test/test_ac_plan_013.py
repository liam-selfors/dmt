# hotdocs-criterion: sha256:32785b1330bdb5d26d200bd605f1db561350ac14a03b7434d86bf484fcf63466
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
    try:
        starts.append(Path(__file__).resolve())
    except Exception:
        pass
    try:
        starts.append(Path(os.getcwd()).resolve() / "x")
    except Exception:
        pass
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if not path.is_file():
            continue
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing
            except OSError:
                pass
        return load_module(str(path), module_name)
    if existing is not None:
        return existing
    raise AssertionError("could not locate dependency " + slug)


def _column(name, type_text, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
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
        "meta": meta,
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, foreign_keys, original_file_path):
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
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest_dict(manifest_types, project_name, nodes):
    return {
        "metadata": manifest_types.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def _build():
    manifest_types = _dep("manifest-types")
    dialect_core = _dep("dialect-core")
    catalog_nodes = [
        _node("table.core.y", "table", None, "y",
              [_column("id", "integer", "INTEGER")], [], None),
        _node("table.core.z", "table", None, "z",
              [_column("id", "integer", "INTEGER")], [], None),
        _node("table.core.orders", "table", None, "orders",
              [_column("id", "integer", "INTEGER")],
              [{
                  "name": "fk_old",
                  "columns": ["id"],
                  "ref_unique_id": "table.core.y",
                  "referenced_columns": ["id"],
                  "on_delete": "no_action",
                  "on_update": "no_action",
                  "cardinality": "many_to_one",
                  "optional": False,
                  "enforcement": "auto",
              }],
              None),
    ]
    manifest_nodes = [
        _node("entity.shop.y", "entity", "shop", "y",
              [_column("id", "integer"), _column("note", "string")], [],
              "models/y.yml"),
        _node("entity.shop.z", "entity", "shop", "z",
              [_column("id", "integer"), _column("note", "string")], [],
              "models/z.yml"),
        _node("entity.shop.orders", "entity", "shop", "orders",
              [_column("id", "integer")], [], "models/orders.yml"),
    ]
    catalog = manifest_types.manifest_from_dict(
        _manifest_dict(manifest_types, None, catalog_nodes))
    manifest = manifest_types.manifest_from_dict(
        _manifest_dict(manifest_types, "shop", manifest_nodes))
    dialect = dialect_core.BaseDialect()
    return manifest, catalog, dialect


def _sql_text(sql):
    if isinstance(sql, (list, tuple)):
        return "\n".join(sql)
    return sql


def test_select_y_plans_only_its_add_column():
    manifest, catalog, dialect = _build()
    p = migration_planner.plan(manifest, catalog, dialect, select=["entity.shop.y"])

    steps = list(field(p, "steps"))
    assert len(steps) == 1, [field(s, "description") for s in steps]
    step = steps[0]
    assert field(step, "kind") == "add_column"
    assert field(step, "unique_id") == "entity.shop.y"
    assert field(step, "relation_key") == "core.y"
    reasons = list(field(step, "reasons"))
    assert len(reasons) == 1
    assert field(reasons[0], "column") == "note"
    assert "note" in _sql_text(field(step, "sql"))

    warnings = list(field(p, "warnings"))
    assert not any(
        "drop_table changes are skipped when selecting" in w for w in warnings
    ), warnings

    enforcement = field(p, "enforcement")
    assert set(enforcement.keys()) == {"entity.shop.y"}


def test_select_orders_plans_only_the_fk_drop():
    manifest, catalog, dialect = _build()
    p = migration_planner.plan(manifest, catalog, dialect, select=["entity.shop.orders"])

    steps = list(field(p, "steps"))
    assert len(steps) == 1, [field(s, "description") for s in steps]
    step = steps[0]
    assert field(step, "kind") == "drop_constraint"
    assert "fk_old" in field(step, "description")
    assert _sql_text(field(step, "sql")) == "ALTER TABLE core.orders DROP CONSTRAINT fk_old"