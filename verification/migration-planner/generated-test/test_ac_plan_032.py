# hotdocs-criterion: sha256:500fe8d6822f67ae6beaf0d7b9e18e6ffb4db31ae7a7ca3a035ece710c924095
"""AC-PLAN-032 (R-PLAN-010): on DuckDB, a table's CREATE INDEX indexes are
dropped before, and re-created after, an alter that they would block."""

import importlib.util
import inspect
import os
import sys
from pathlib import Path

import pytest

import migration_planner

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dirs():
    found = []
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        if p.name == "gen" and p not in found:
            found.append(p)
        cand = p / "gen"
        if cand.is_dir() and cand not in found:
            found.append(cand)
    cwd_gen = Path(os.getcwd()).resolve() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in found:
        found.append(cwd_gen)
    return found


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        path = flat if flat.is_file() else base / module_name / "__init__.py"
        if not path.is_file():
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            f = getattr(existing, "__file__", None)
            if f and Path(f).resolve() == path.resolve():
                return existing
        return load_module(str(path), module_name)
    return None


def _is_duckdb_dialect(obj):
    try:
        return getattr(obj, "name", None) == "duckdb" and hasattr(obj, "create_table")
    except Exception:
        return False


def get_duckdb_dialect():
    registry = None
    try:
        registry = load_dependency("dialect-registry")
    except Exception:
        registry = None
    if registry is not None:
        for fname in (
            "get_dialect",
            "dialect_for",
            "load_dialect",
            "resolve_dialect",
            "make_dialect",
            "dialect_for_adapter",
            "create_dialect",
        ):
            fn = getattr(registry, fname, None)
            if not callable(fn):
                continue
            for args, kwargs in (
                (("duckdb",), {}),
                ((), {"adapter_type": "duckdb"}),
                (({"type": "duckdb"},), {}),
            ):
                try:
                    d = fn(*args, **kwargs)
                except Exception:
                    continue
                if _is_duckdb_dialect(d):
                    return d
    mod = None
    try:
        mod = load_dependency("dialect-duckdb")
    except Exception:
        mod = None
    assert mod is not None, "dialect-duckdb is not available"
    for _, obj in list(vars(mod).items()):
        if inspect.isclass(obj) and getattr(obj, "name", None) == "duckdb":
            try:
                d = obj()
            except Exception:
                continue
            if _is_duckdb_dialect(d):
                return d
    for fname in ("get_dialect", "dialect", "make_dialect", "create_dialect"):
        fn = getattr(mod, fname, None)
        if callable(fn):
            try:
                d = fn()
            except Exception:
                continue
            if _is_duckdb_dialect(d):
                return d
    raise AssertionError("could not obtain the duckdb dialect")


def get_manifest_types():
    mt = load_dependency("manifest-types")
    assert mt is not None, "manifest-types is not available"
    return mt


def column(name, type_, nullable=True, default=None, identity=False):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def entity(name, columns, primary_key, foreign_keys=(), indexes=()):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "main",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": list(foreign_keys),
        "checks": [],
        "indexes": list(indexes),
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def parent_columns():
    return [
        column("id", "bigint", nullable=False, identity=True),
        column("kind", "string(40)"),
        column("note", "string(40)"),
    ]


def build_manifest(parent_cols):
    manifest_types = get_manifest_types()
    parent = entity(
        "parent",
        parent_cols,
        {"name": "pk_parent", "columns": ["id"], "enforcement": "auto"},
        indexes=[
            {"name": "ix_parent_kind", "columns": ["kind"], "unique": False},
            {"name": "ux_parent_note", "columns": ["note"], "unique": True},
        ],
    )
    child = entity(
        "child",
        [column("child_id", "bigint", nullable=False), column("parent_id", "bigint")],
        {"name": "pk_child", "columns": ["child_id"], "enforcement": "auto"},
        foreign_keys=[
            {
                "name": "fk_child_parent",
                "columns": ["parent_id"],
                "ref_unique_id": "entity.shop.parent",
                "referenced_columns": ["id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "test",
            }
        ],
    )
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.parent": parent, "entity.shop.child": child},
    }
    return manifest_types.manifest_from_dict(d)


def resolve_modes(node, dialect, fallback):
    try:
        core = load_dependency("dialect-core")
        r = core.resolve_enforcement(node, dialect.capabilities)
        modes = dict(field(r, "modes"))
        if modes:
            return modes
    except Exception:
        pass
    return dict(fallback)


def setup_database(dialect, extra_null_row=False):
    con = duckdb.connect(":memory:")
    base = build_manifest(parent_columns())
    dialect.bind(base)
    nodes = field(base, "nodes")
    fallbacks = {
        "entity.shop.parent": {"pk_parent": "native"},
        "entity.shop.child": {"pk_child": "native", "fk_child_parent": "test"},
    }
    for uid in ("entity.shop.parent", "entity.shop.child"):
        node = nodes[uid]
        modes = resolve_modes(node, dialect, fallbacks[uid])
        for sql in dialect.create_table(node, modes, indexes=False):
            con.execute(sql)
        for idx in field(node, "indexes"):
            for sql in dialect.create_index(node, idx):
                con.execute(sql)
    con.execute(
        "INSERT INTO main.parent (kind, note) VALUES ('a', 'n'), ('b', 'm'), ('c', 'o')"
    )
    con.execute("INSERT INTO main.child (child_id, parent_id) VALUES (10, 1)")
    if extra_null_row:
        con.execute("INSERT INTO main.parent (id, kind, note) VALUES (5, 'e', NULL)")
    return con


def introspect(con, dialect):
    queries = dialect.introspection_queries(["main"])
    rows = {}
    for name, sql in queries.items():
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        rows[name] = [dict(zip(cols, r)) for r in cur.fetchall()]
    return dialect.build_catalog(rows)


def steps_of(p):
    return list(field(p, "steps"))


def group_kinds(steps):
    return [field(g, "kind") for g in migration_planner.group_steps(steps)]


def parent_indexes(con):
    return sorted(
        r[0]
        for r in con.execute(
            "SELECT index_name FROM duckdb_indexes() WHERE table_name = 'parent'"
        ).fetchall()
    )


def execute_commit(con, steps):
    con.execute("BEGIN")
    for s in steps:
        con.execute(field(s, "sql"))
    con.execute("COMMIT")


def test_ac_plan_032_add_not_null_column_with_default():
    dialect = get_duckdb_dialect()
    con = setup_database(dialect)
    catalog = introspect(con, dialect)

    cols = parent_columns() + [column("label", "string(40)", nullable=False, default="'x'")]
    manifest = build_manifest(cols)
    p = migration_planner.plan(manifest, catalog, dialect)
    steps = steps_of(p)

    groups = migration_planner.group_steps(steps)
    assert [field(g, "kind") for g in groups] == [
        "drop_index",
        "drop_index",
        "add_column",
        "add_index",
        "add_index",
    ], [field(s, "sql") for s in steps]
    descs = [field(g, "description") for g in groups]
    assert "ix_parent_kind" in descs[0]
    assert "ux_parent_note" in descs[1]
    assert "label" in (
        descs[2] + " " + " ".join(field(s, "sql") for s in field(groups[2], "steps"))
    )
    assert "ix_parent_kind" in descs[3]
    assert "ux_parent_note" in descs[4]

    execute_commit(con, steps)

    assert con.execute("SELECT id, label FROM main.parent ORDER BY id").fetchall() == [
        (1, "x"),
        (2, "x"),
        (3, "x"),
    ]
    assert con.execute("SELECT child_id, parent_id FROM main.child").fetchall() == [(10, 1)]
    assert parent_indexes(con) == ["ix_parent_kind", "ux_parent_note"]

    con.execute("INSERT INTO main.parent (kind, note) VALUES ('d', 'p')")
    assert con.execute("SELECT id FROM main.parent WHERE kind = 'd'").fetchall() == [(4,)]

    with pytest.raises(Exception) as exc:
        con.execute("INSERT INTO main.parent (id, note) VALUES (99, 'n')")
    assert "duplicate" in str(exc.value).lower()

    catalog2 = introspect(con, dialect)
    p2 = migration_planner.plan(manifest, catalog2, dialect)
    assert steps_of(p2) == [], [field(s, "sql") for s in steps_of(p2)]


def test_ac_plan_032_add_nullable_column_without_default():
    dialect = get_duckdb_dialect()
    con = setup_database(dialect)
    catalog = introspect(con, dialect)

    cols = parent_columns() + [column("label", "string(40)")]
    manifest = build_manifest(cols)
    p = migration_planner.plan(manifest, catalog, dialect)
    steps = steps_of(p)

    assert group_kinds(steps) == ["add_column"], [field(s, "sql") for s in steps]
    kinds = [field(s, "kind") for s in steps]
    assert "drop_index" not in kinds
    assert "add_index" not in kinds
    assert "create_index" not in kinds


def _note_not_null_manifest():
    cols = parent_columns()
    cols[2] = column("note", "string(40)", nullable=False)
    return build_manifest(cols)


def test_ac_plan_032_alter_nullable_drops_and_recreates_indexes():
    dialect = get_duckdb_dialect()
    con = setup_database(dialect)
    catalog = introspect(con, dialect)

    p = migration_planner.plan(_note_not_null_manifest(), catalog, dialect)
    steps = steps_of(p)
    groups = migration_planner.group_steps(steps)
    assert [field(g, "kind") for g in groups] == [
        "drop_index",
        "drop_index",
        "alter_column_nullable",
        "add_index",
        "add_index",
    ], [field(s, "sql") for s in steps]
    descs = [field(g, "description") for g in groups]
    assert "ix_parent_kind" in descs[0]
    assert "ux_parent_note" in descs[1]
    assert "ix_parent_kind" in descs[3]
    assert "ux_parent_note" in descs[4]

    execute_commit(con, steps)
    assert parent_indexes(con) == ["ix_parent_kind", "ux_parent_note"]


def test_ac_plan_032_failed_alter_nullable_rolls_back_indexes():
    dialect = get_duckdb_dialect()
    con = setup_database(dialect, extra_null_row=True)
    catalog = introspect(con, dialect)
    before = con.execute("SELECT * FROM main.parent ORDER BY id").fetchall()

    p = migration_planner.plan(_note_not_null_manifest(), catalog, dialect)
    steps = steps_of(p)
    assert "alter_column_nullable" in [field(s, "kind") for s in steps]

    con.execute("BEGIN")
    failed = None
    for s in steps:
        try:
            con.execute(field(s, "sql"))
        except Exception:
            failed = s
            break
    assert failed is not None, "expected the alter_column_nullable statement to fail"
    assert field(failed, "kind") == "alter_column_nullable"
    con.execute("ROLLBACK")

    assert parent_indexes(con) == ["ix_parent_kind", "ux_parent_note"]
    assert con.execute("SELECT * FROM main.parent ORDER BY id").fetchall() == before