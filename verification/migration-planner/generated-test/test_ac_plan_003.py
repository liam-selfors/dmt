# hotdocs-criterion: sha256:fe54d20e8ca518ed6b067c911e74e6c6eb7b1d9bfe6bdc9947d8dcf364e42abe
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


def _candidate_gen_dirs():
    seen = []
    try:
        here = Path(migration_planner.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                seen.append(p)
    except Exception:
        pass
    try:
        for p in Path(__file__).resolve().parents:
            if (p / "gen").is_dir():
                seen.append(p / "gen")
            if p.name == "gen":
                seen.append(p)
    except Exception:
        pass
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        seen.append(cwd_gen)
    out = []
    for p in seen:
        if p not in out:
            out.append(p)
    return out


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
    raise AssertionError("cannot locate dependency " + slug)


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _manifest(mt, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def _entity(mt, name, columns, foreign_keys=None):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        columns=columns,
        foreign_keys=foreign_keys or [],
        original_file_path="models/" + name + ".yml",
    )


def _col(mt, name, type_text, nullable=True):
    return mt.Column(name=name, type=type_text, nullable=nullable)


def _build_inputs(mt, dialect):
    customer = _entity(mt, "customer", [_col(mt, "id", "bigint", nullable=False)])
    orders = _entity(
        mt,
        "orders",
        [_col(mt, "id", "bigint", nullable=False), _col(mt, "note", "string")],
        [
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
            )
        ],
    )
    manifest = _manifest(mt, [orders, customer])

    prev_old = _entity(mt, "old", [_col(mt, "id", "bigint", nullable=False)])
    prev_orders = _entity(
        mt,
        "orders",
        [_col(mt, "id", "bigint", nullable=False), _col(mt, "legacy", "string")],
        [
            mt.ForeignKey(
                name="fk_old",
                columns=["legacy"],
                ref_unique_id="entity.shop.old",
                referenced_columns=["id"],
            )
        ],
    )
    previous = _manifest(mt, [prev_orders, prev_old])

    rows = {
        "tables": [
            {"table_schema": "core", "table_name": "orders", "comment": None},
            {"table_schema": "core", "table_name": "old", "comment": None},
        ],
        "columns": [
            {"table_schema": "core", "table_name": "orders", "column_name": "id",
             "ordinal_position": 1, "data_type": "BIGINT", "is_nullable": "NO",
             "column_default": None, "comment": None, "is_identity": "NO"},
            {"table_schema": "core", "table_name": "orders", "column_name": "legacy",
             "ordinal_position": 2, "data_type": "VARCHAR", "is_nullable": "YES",
             "column_default": None, "comment": None, "is_identity": "NO"},
            {"table_schema": "core", "table_name": "old", "column_name": "id",
             "ordinal_position": 1, "data_type": "BIGINT", "is_nullable": "NO",
             "column_default": None, "comment": None, "is_identity": "NO"},
        ],
        "key_constraints": [],
        "foreign_keys": [
            {"table_schema": "core", "table_name": "orders", "constraint_name": "fk_old",
             "column_name": "legacy", "ordinal_position": 1, "ref_schema": "core",
             "ref_table": "old", "ref_column": "id", "on_delete": None,
             "on_update": None},
        ],
        "checks": [],
        "indexes": [],
    }
    catalog = dialect.build_catalog(rows)
    return manifest, catalog, previous


def test_ac_plan_003_phase_order():
    mt = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")
    dialect = dialect_core.BaseDialect()
    manifest, catalog, previous = _build_inputs(mt, dialect)

    p = migration_planner.plan(manifest, catalog, dialect, previous=previous)

    steps = list(field(p, "steps"))
    sqls = [field(s, "sql").strip() for s in steps]
    assert len(steps) == 7, sqls

    phases = [field(s, "phase") for s in steps]
    assert phases == [
        "create_schema",
        "drop_constraint",
        "create_table",
        "alter_column",
        "add_constraint",
        "drop",
        "drop",
    ], sqls

    assert [field(s, "index") for s in steps] == [1, 2, 3, 4, 5, 6, 7]

    assert sqls[0] == "CREATE SCHEMA IF NOT EXISTS core"
    assert sqls[1] == "ALTER TABLE core.orders DROP CONSTRAINT fk_old"
    assert sqls[2].startswith("CREATE TABLE core.customer (")
    assert sqls[3] == "ALTER TABLE core.orders ADD COLUMN note VARCHAR"
    assert sqls[4] == (
        "ALTER TABLE core.orders ADD CONSTRAINT fk_orders_customer "
        "FOREIGN KEY (id) REFERENCES core.customer (id)"
    )
    assert sqls[5] == "ALTER TABLE core.orders DROP COLUMN legacy"
    assert sqls[6] == "DROP TABLE core.old"

    assert field(steps[2], "relation_key") == "core.customer"
    assert field(steps[6], "relation_key") == "core.old"

    assert field(p, "has_destructive") is True

    summary = field(p, "summary")
    assert field(summary, "additive") == 3
    assert field(summary, "safe") == 1
    assert field(summary, "destructive") == 2