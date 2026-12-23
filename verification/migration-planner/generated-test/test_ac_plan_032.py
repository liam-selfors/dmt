# hotdocs-criterion: sha256:6805f976226f6d7839336b4ac139ca69f64ee4ec38e080e7de2a83ee8694fb89
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_candidates():
    out = []
    try:
        for p in Path(migration_planner.__file__).resolve().parents:
            if p.name == "gen":
                out.append(p)
    except Exception:
        pass
    try:
        cwd = Path.cwd().resolve()
        for p in [cwd] + list(cwd.parents):
            if (p / "gen").is_dir():
                out.append(p / "gen")
    except Exception:
        pass
    return out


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


def load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    if path is None:
        raise AssertionError("dependency " + slug + " not found under any gen directory")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


_DEPS = {}


def deps():
    if not _DEPS:
        _DEPS["manifest_types"] = load_dep("manifest-types")
        _DEPS["dialect_core"] = load_dep("dialect-core")
        _DEPS["dialect_registry"] = load_dep("dialect-registry")
    return _DEPS


def get_duckdb():
    return pytest.importorskip("duckdb")


def get_duckdb_dialect():
    dialect_registry = deps()["dialect_registry"]
    names = (
        "get_dialect",
        "dialect_for",
        "load_dialect",
        "resolve_dialect",
        "make_dialect",
        "dialect_for_adapter",
        "create_dialect",
        "new_dialect",
        "dialect",
    )
    attempts = (
        (("duckdb",), {}),
        ((), {"adapter_type": "duckdb"}),
        (("duckdb",), {"repo_root": None}),
        (("duckdb", None), {}),
    )
    errors = []
    for name in names:
        fn = getattr(dialect_registry, name, None)
        if not callable(fn) or isinstance(fn, type):
            continue
        for args, kwargs in attempts:
            try:
                d = fn(*args, **kwargs)
            except TypeError as e:
                errors.append(name + ": " + repr(e))
                continue
            if d is not None and hasattr(d, "capabilities"):
                return d
    for name in ("DIALECTS", "REGISTRY", "dialects", "_DIALECTS"):
        reg = getattr(dialect_registry, name, None)
        if isinstance(reg, dict) and "duckdb" in reg:
            d = reg["duckdb"]
            if isinstance(d, type) or (callable(d) and not hasattr(d, "capabilities")):
                d = d()
            return d
    raise AssertionError(
        "could not obtain the duckdb dialect from dialect-registry: " + "; ".join(errors)
    )


def build_manifest(label=None, note_not_null=False):
    M = deps()["manifest_types"]
    parent_cols = [
        M.Column(name="id", type="bigint", nullable=False, identity=True),
        M.Column(name="kind", type="string(40)", nullable=True),
        M.Column(name="note", type="string(40)", nullable=not note_not_null),
    ]
    if label == "not_null_default":
        parent_cols.append(M.Column(name="label", type="string(40)", nullable=False, default="'x'"))
    elif label == "nullable":
        parent_cols.append(M.Column(name="label", type="string(40)", nullable=True, default=None))
    parent = M.Node(
        unique_id="entity.shop.parent",
        resource_type="entity",
        package="shop",
        name="parent",
        database=None,
        schema="main",
        columns=parent_cols,
        primary_key=M.KeyConstraint(name="pk_parent", columns=["id"], enforcement="auto"),
        indexes=[
            M.Index(name="ix_parent_kind", columns=["kind"], unique=False),
            M.Index(name="ux_parent_note", columns=["note"], unique=True),
        ],
        original_file_path="models/parent.yml",
    )
    child = M.Node(
        unique_id="entity.shop.child",
        resource_type="entity",
        package="shop",
        name="child",
        database=None,
        schema="main",
        columns=[
            M.Column(name="child_id", type="bigint", nullable=False),
            M.Column(name="parent_id", type="bigint", nullable=True),
        ],
        primary_key=M.KeyConstraint(name="pk_child", columns=["child_id"], enforcement="auto"),
        foreign_keys=[
            M.ForeignKey(
                name="fk_child_parent",
                columns=["parent_id"],
                ref_unique_id="entity.shop.parent",
                referenced_columns=["id"],
                enforcement="test",
            )
        ],
        original_file_path="models/child.yml",
    )
    return M.Manifest(
        metadata=M.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.parent": parent, "entity.shop.child": child},
    )


def query_rows(con, sql):
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def introspect(con, dialect):
    queries = dialect.introspection_queries(["main"])
    rows = {}
    for name, sql in queries.items():
        rows[name] = query_rows(con, sql)
    return dialect.build_catalog(rows)


def make_db(extra_null_row=False):
    duckdb = get_duckdb()
    dialect_core = deps()["dialect_core"]
    dialect = get_duckdb_dialect()
    base = build_manifest()
    dialect.bind(base)
    con = duckdb.connect(":memory:")
    for uid in ("entity.shop.parent", "entity.shop.child"):
        node = base.nodes[uid]
        resolved = dialect_core.resolve_enforcement(node, dialect.capabilities)
        modes = field(resolved, "modes")
        for stmt in dialect.create_table(node, modes, indexes=False):
            con.execute(stmt)
        for idx in node.indexes:
            for stmt in dialect.create_index(node, idx):
                con.execute(stmt)
    con.execute("INSERT INTO main.parent (kind, note) VALUES ('a', 'n')")
    con.execute("INSERT INTO main.parent (kind, note) VALUES ('b', 'm')")
    con.execute("INSERT INTO main.parent (kind, note) VALUES ('c', 'o')")
    con.execute("INSERT INTO main.child (child_id, parent_id) VALUES (10, 1)")
    if extra_null_row:
        con.execute("INSERT INTO main.parent (id, kind, note) VALUES (5, 'e', NULL)")
    catalog = introspect(con, dialect)
    return con, dialect, catalog


def steps_of(p):
    return list(field(p, "steps"))


def kinds(steps):
    return [field(s, "kind") for s in steps]


def descriptions(steps):
    return [field(s, "description") for s in steps]


def run_committed(con, steps):
    con.execute("BEGIN")
    for s in steps:
        con.execute(field(s, "sql"))
    con.execute("COMMIT")


def parent_indexes(con):
    rows = con.execute(
        "SELECT index_name FROM duckdb_indexes() "
        "WHERE lower(schema_name) = 'main' AND lower(table_name) = 'parent'"
    ).fetchall()
    return {r[0].lower() for r in rows}


def test_add_not_null_column_drops_and_recreates_indexes():
    con, dialect, catalog = make_db()
    manifest = build_manifest(label="not_null_default")
    p = migration_planner.plan(manifest, catalog, dialect)
    steps = steps_of(p)
    assert kinds(steps) == ["drop_index", "drop_index", "add_column", "add_index", "add_index"]
    descs = descriptions(steps)
    assert descs[0] == "drop index ix_parent_kind on main.parent"
    assert descs[1] == "drop index ux_parent_note on main.parent"
    assert descs[3] == "create index ix_parent_kind on main.parent"
    assert descs[4] == "create index ux_parent_note on main.parent"
    add_reasons = field(steps[2], "reasons")
    assert add_reasons and field(add_reasons[0], "column") == "label"

    run_committed(con, steps)

    assert con.execute("SELECT id, label FROM main.parent ORDER BY id").fetchall() == [
        (1, "x"),
        (2, "x"),
        (3, "x"),
    ]
    assert con.execute("SELECT child_id, parent_id FROM main.child").fetchall() == [(10, 1)]
    assert {"ix_parent_kind", "ux_parent_note"} <= parent_indexes(con)

    con.execute("INSERT INTO main.parent (kind, note) VALUES ('d', 'p')")
    assert con.execute("SELECT id FROM main.parent WHERE kind = 'd'").fetchall() == [(4,)]

    with pytest.raises(Exception) as exc:
        con.execute("INSERT INTO main.parent (id, note) VALUES (99, 'n')")
    assert "duplicate" in str(exc.value).lower()

    fresh_dialect = get_duckdb_dialect()
    fresh_catalog = introspect(con, fresh_dialect)
    again = migration_planner.plan(manifest, fresh_catalog, fresh_dialect)
    assert steps_of(again) == []


def test_add_nullable_column_has_no_index_steps():
    con, dialect, catalog = make_db()
    manifest = build_manifest(label="nullable")
    p = migration_planner.plan(manifest, catalog, dialect)
    steps = steps_of(p)
    assert kinds(steps) == ["add_column"]
    assert field(field(steps[0], "reasons")[0], "column") == "label"


def test_alter_nullable_drops_and_recreates_indexes():
    con, dialect, catalog = make_db()
    manifest = build_manifest(note_not_null=True)
    p = migration_planner.plan(manifest, catalog, dialect)
    steps = steps_of(p)
    assert kinds(steps) == [
        "drop_index",
        "drop_index",
        "alter_column_nullable",
        "add_index",
        "add_index",
    ]
    descs = descriptions(steps)
    assert descs[0] == "drop index ix_parent_kind on main.parent"
    assert descs[1] == "drop index ux_parent_note on main.parent"
    assert descs[3] == "create index ix_parent_kind on main.parent"
    assert descs[4] == "create index ux_parent_note on main.parent"
    run_committed(con, steps)
    assert {"ix_parent_kind", "ux_parent_note"} <= parent_indexes(con)


def test_failed_alter_nullable_rolls_back_indexes():
    con, dialect, catalog = make_db(extra_null_row=True)
    before = con.execute("SELECT id, kind, note FROM main.parent ORDER BY id").fetchall()
    assert before == [(1, "a", "n"), (2, "b", "m"), (3, "c", "o"), (5, "e", None)]

    manifest = build_manifest(note_not_null=True)
    p = migration_planner.plan(manifest, catalog, dialect)
    steps = steps_of(p)
    assert "alter_column_nullable" in kinds(steps)

    failed_kind = None
    con.execute("BEGIN")
    for s in steps:
        try:
            con.execute(field(s, "sql"))
        except Exception:
            failed_kind = field(s, "kind")
            break
    con.execute("ROLLBACK")
    assert failed_kind == "alter_column_nullable"

    assert {"ix_parent_kind", "ux_parent_note"} <= parent_indexes(con)
    after = con.execute("SELECT id, kind, note FROM main.parent ORDER BY id").fetchall()
    assert after == before