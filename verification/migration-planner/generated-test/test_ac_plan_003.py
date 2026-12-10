# hotdocs-criterion: sha256:4bdc668830c1024fd440839f7f058ef4112328b260ea1535b54a39ddbacd4d4b
"""AC-PLAN-003: steps follow the phase order of Plan.md (R-PLAN-003)."""

import importlib.util
import re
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
    starts = [Path(migration_planner.__file__).resolve(), Path.cwd().resolve()]
    for start in starts:
        chain = [start] + list(start.parents)
        for p in chain:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dependency_path(slug):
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    path = _dependency_path(slug)
    if existing is not None and getattr(existing, "__file__", None):
        if path is None or Path(existing.__file__).resolve() == path.resolve():
            return existing
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


def _norm(sql):
    return re.sub(r"\s+", " ", sql).strip()


def _col(name, type_text, *, nullable=True, physical=None):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta,
        "renamed_from": None,
    }


def _fk(name, columns, ref, ref_cols):
    return {
        "name": name,
        "columns": columns,
        "ref_unique_id": ref,
        "referenced_columns": ref_cols,
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(unique_id, resource_type, package, name, columns, *,
          primary_key=None, foreign_keys=None, path=None):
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
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path,
    }


def _entity(name, columns, **kw):
    return _node("entity.shop." + name, "entity", "shop", name, columns,
                 path="models/" + name + ".yml", **kw)


def _table(name, columns, **kw):
    return _node("table.core." + name, "table", None, name, columns, **kw)


def _manifest(mt, project_name, nodes):
    d = {
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }
    return mt.manifest_from_dict(d)


def _build(mt):
    customer = _entity(
        "customer",
        [_col("id", "bigint", nullable=False)],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    orders = _entity(
        "orders",
        [_col("id", "bigint"), _col("note", "string")],
        foreign_keys=[_fk("fk_orders_customer", ["id"], "entity.shop.customer", ["id"])],
    )
    manifest = _manifest(mt, "shop", [orders, customer])

    cat_orders = _table(
        "orders",
        [
            _col("id", "bigint", physical="BIGINT"),
            _col("legacy", "bigint", physical="BIGINT"),
        ],
        foreign_keys=[_fk("fk_old", ["legacy"], "table.core.old", ["id"])],
    )
    cat_old = _table("old", [_col("id", "bigint", physical="BIGINT")])
    catalog = _manifest(mt, None, [cat_orders, cat_old])

    prev_orders = _entity(
        "orders",
        [_col("id", "bigint"), _col("legacy", "bigint")],
        foreign_keys=[_fk("fk_old", ["legacy"], "entity.shop.old", ["id"])],
    )
    prev_old = _entity("old", [_col("id", "bigint")])
    previous = _manifest(mt, "shop", [prev_orders, prev_old])
    return manifest, catalog, previous


def test_ac_plan_003_phase_order():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    manifest, catalog, previous = _build(mt)
    dialect = dc.BaseDialect()

    p = migration_planner.plan(manifest, catalog, dialect, previous=previous)

    steps = list(field(p, "steps"))
    phases = [field(s, "phase") for s in steps]
    sqls = [_norm(field(s, "sql")) for s in steps]

    assert phases == [
        "create_schema",
        "drop_constraint",
        "create_table",
        "alter_column",
        "add_constraint",
        "drop",
        "drop",
    ], sqls

    assert sqls[0] == "CREATE SCHEMA IF NOT EXISTS core"
    assert sqls[1] == "ALTER TABLE core.orders DROP CONSTRAINT fk_old"
    assert sqls[2].startswith("CREATE TABLE core.customer (")
    assert sqls[3] == "ALTER TABLE core.orders ADD COLUMN note VARCHAR"
    assert sqls[4].startswith(
        "ALTER TABLE core.orders ADD CONSTRAINT fk_orders_customer FOREIGN KEY (id) "
        "REFERENCES core.customer (id)"
    )
    assert sqls[5] == "ALTER TABLE core.orders DROP COLUMN legacy"
    assert sqls[6] == "DROP TABLE core.old"

    assert field(steps[2], "unique_id") == "entity.shop.customer"
    for s in (steps[1], steps[3], steps[4], steps[5]):
        assert field(s, "relation_key") == "core.orders"
    assert field(steps[6], "relation_key") == "core.old"

    assert [field(s, "index") for s in steps] == list(range(1, len(steps) + 1))

    assert field(p, "has_destructive") is True
    summary = field(p, "summary")
    assert field(summary, "additive") == 4
    assert field(summary, "safe") == 1
    assert field(summary, "destructive") == 2