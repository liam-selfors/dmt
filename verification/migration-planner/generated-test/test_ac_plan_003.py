# hotdocs-criterion: sha256:6ee445cefd08f0def07b5faaed3f27ce14cfdc8f26a028fac74f98e89b6d58bb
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


def _gen_dir():
    return next(p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f is not None and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_, nullable=True, physical=None):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": meta, "renamed_from": None}


def _fk(name, columns, ref, ref_cols):
    return {"name": name, "columns": columns, "ref_unique_id": ref,
            "referenced_columns": ref_cols, "on_delete": "no_action",
            "on_update": "no_action", "cardinality": "many_to_one",
            "optional": False, "enforcement": "auto"}


def _node(unique_id, resource_type, package, name, schema, columns,
          primary_key=None, foreign_keys=None, path=None):
    return {"unique_id": unique_id, "resource_type": resource_type, "package": package,
            "name": name, "database": None, "schema": schema, "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
            "columns": columns, "primary_key": primary_key, "unique_keys": [],
            "foreign_keys": foreign_keys or [], "checks": [], "indexes": [],
            "physical": {}, "grants": [], "renamed_from": None,
            "original_file_path": path}


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def _build():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    catalog = _manifest(mt, None, [
        _node("table.core.orders", "table", None, "orders", "core",
              [_column("id", "integer", nullable=False, physical="INTEGER"),
               _column("legacy", "integer", physical="INTEGER")],
              foreign_keys=[_fk("fk_old", ["legacy"], "table.core.old", ["id"])]),
        _node("table.core.old", "table", None, "old", "core",
              [_column("id", "integer", nullable=False, physical="INTEGER")]),
    ])

    previous = _manifest(mt, "shop", [
        _node("entity.shop.orders", "entity", "shop", "orders", "core",
              [_column("id", "integer", nullable=False),
               _column("legacy", "integer")],
              foreign_keys=[_fk("fk_old", ["legacy"], "entity.shop.old", ["id"])],
              path="models/orders.yml"),
        _node("entity.shop.old", "entity", "shop", "old", "core",
              [_column("id", "integer", nullable=False)],
              path="models/old.yml"),
    ])

    manifest = _manifest(mt, "shop", [
        _node("entity.shop.orders", "entity", "shop", "orders", "core",
              [_column("id", "integer", nullable=False),
               _column("note", "string")],
              foreign_keys=[_fk("fk_orders_customer", ["id"], "entity.shop.customer", ["id"])],
              path="models/orders.yml"),
        _node("entity.shop.customer", "entity", "shop", "customer", "core",
              [_column("id", "integer", nullable=False)],
              primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
              path="models/customer.yml"),
    ])

    dialect = dc.BaseDialect()
    return manifest, catalog, previous, dialect


def _norm(sql):
    return " ".join(sql.replace('"', "").split())


def test_ac_plan_003_phase_order_and_summary():
    manifest, catalog, previous, dialect = _build()
    p = migration_planner.plan(manifest, catalog, dialect, previous=previous)

    steps = list(field(p, "steps"))
    groups = migration_planner.group_steps(steps)

    def group_sql(g):
        return _norm("\n".join(field(s, "sql") for s in field(g, "steps")))

    def group_phase(g):
        phases = {field(s, "phase") for s in field(g, "steps")}
        assert len(phases) == 1, phases
        return phases.pop()

    described = [(group_phase(g), group_sql(g)) for g in groups]
    assert len(groups) == 7, described

    expected = [
        ("create_schema", "CREATE SCHEMA IF NOT EXISTS core"),
        ("drop_constraint", "DROP CONSTRAINT fk_old"),
        ("create_table", "CREATE TABLE core.customer"),
        ("alter_column", "ADD COLUMN note"),
        ("add_constraint", "ADD CONSTRAINT fk_orders_customer"),
        ("drop", "DROP COLUMN legacy"),
        ("drop", "DROP TABLE core.old"),
    ]
    for (phase, sql), (exp_phase, exp_sql) in zip(described, expected):
        assert phase == exp_phase, described
        assert exp_sql in sql, described

    assert "ALTER TABLE core.orders" in described[1][1]
    assert "ALTER TABLE core.orders" in described[3][1]
    assert "ALTER TABLE core.orders" in described[4][1]
    assert "ALTER TABLE core.orders" in described[5][1]

    # Step indexes are 1-based and consecutive.
    assert [field(s, "index") for s in steps] == list(range(1, len(steps) + 1))

    assert field(p, "has_destructive") is True
    summary = field(p, "summary")
    assert field(summary, "additive") == 4
    assert field(summary, "safe") == 1
    assert field(summary, "destructive") == 2

    classes = [field(g, "classification") for g in groups]
    assert classes == ["additive", "safe", "additive", "additive", "additive",
                       "destructive", "destructive"]