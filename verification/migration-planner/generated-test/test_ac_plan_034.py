# hotdocs-criterion: sha256:9ccc73f88ac36e78fb1ba9bab6efc9a2b18ac993bb1392a1e2c44849bfda57a4
"""AC-PLAN-034: a DuckDB rebuild keeps the native foreign keys the model keeps (R-PLAN-005, D15)."""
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


def _gen_dirs():
    out = []
    for p in Path(migration_planner.__file__).resolve().parents:
        if p.name == "gen":
            out.append(p)
    cwd_gen = Path(os.getcwd()) / "gen"
    if cwd_gen.is_dir():
        out.append(cwd_gen.resolve())
    return out


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


_CACHE = {}


def _load_dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    if path is None:
        pytest.fail("dependency " + slug + " not found under gen/")
    real = os.path.realpath(str(path))
    # Prefer a copy already loaded (e.g. by the planner itself), under any key.
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        try:
            if os.path.realpath(f) == real:
                _CACHE[slug] = mod
                return mod
        except (OSError, TypeError, ValueError):
            continue
    mod = load_module(str(path), module_name)
    _CACHE[slug] = mod
    return mod


@pytest.fixture
def duckdb():
    return pytest.importorskip("duckdb")


def make_dialect():
    dialect_duckdb = _load_dep("dialect-duckdb")
    candidates = []
    for value in list(vars(dialect_duckdb).values()):
        if (
            isinstance(value, type)
            and getattr(value, "__module__", None) == dialect_duckdb.__name__
            and hasattr(value, "rebuild_table")
            and hasattr(value, "introspection_queries")
        ):
            candidates.append(value)
    for cls in candidates:
        try:
            inst = cls()
        except TypeError:
            continue
        if getattr(inst, "name", None) == "duckdb":
            return inst
    for fname in ("dialect", "get_dialect", "make_dialect", "new_dialect", "create_dialect"):
        fn = getattr(dialect_duckdb, fname, None)
        if callable(fn):
            try:
                inst = fn()
            except TypeError:
                continue
            if getattr(inst, "name", None) == "duckdb":
                return inst
    raise AssertionError("no duckdb dialect found in dialect_duckdb")


# ---------------------------------------------------------------- model


def col(name, type_, nullable=True, identity=False):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": identity, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def fk(name, columns, ref, ref_columns, enforcement):
    return {
        "name": name, "columns": columns, "ref_unique_id": "entity.shop." + ref,
        "referenced_columns": ref_columns, "on_delete": "no_action",
        "on_update": "no_action", "cardinality": "many_to_one",
        "optional": False, "enforcement": enforcement,
    }


def entity(name, columns, pk, fks=None, checks=None, indexes=None):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": "main",
        "source_name": None, "description": "", "subject_area": None,
        "tags": [], "owner": None, "meta": {}, "columns": columns,
        "primary_key": pk, "unique_keys": [], "foreign_keys": fks or [],
        "checks": checks or [], "indexes": indexes or [], "physical": {},
        "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def build_manifest(fk_child_parent_mode="native", child_checks=None, node_checks=None):
    manifest_types = _load_dep("manifest-types")
    parent = entity(
        "parent",
        [col("parent_id", "bigint", nullable=False), col("kind", "string(40)")],
        {"name": "pk_parent", "columns": ["parent_id"], "enforcement": "native"},
    )
    owner = entity(
        "owner",
        [col("owner_id", "bigint", nullable=False)],
        {"name": "pk_owner", "columns": ["owner_id"], "enforcement": "native"},
    )
    child = entity(
        "child",
        [
            col("child_id", "bigint", nullable=False, identity=True),
            col("parent_id", "bigint"),
            col("note", "string(40)"),
            col("owner_id", "bigint"),
        ],
        {"name": "pk_child", "columns": ["child_id"], "enforcement": "native"},
        fks=[
            fk("fk_child_parent", ["parent_id"], "parent", ["parent_id"], fk_child_parent_mode),
            fk("fk_child_owner", ["owner_id"], "owner", ["owner_id"], "native"),
        ],
        checks=child_checks,
        indexes=[{"name": "ix_child_note", "columns": ["note"], "unique": False}],
    )
    node = entity(
        "node",
        [col("node_id", "bigint", nullable=False), col("up_id", "bigint")],
        {"name": "pk_node", "columns": ["node_id"], "enforcement": "native"},
        fks=[fk("fk_node_up", ["up_id"], "node", ["node_id"], "native")],
        checks=node_checks,
    )
    nodes = {}
    for n in (parent, owner, child, node):
        nodes[n["unique_id"]] = n
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    })


def native_modes(node):
    modes = {}
    pk = field(node, "primary_key")
    if pk is not None:
        modes[field(pk, "name")] = "native"
    for k in field(node, "unique_keys"):
        modes[field(k, "name")] = "native"
    for k in field(node, "foreign_keys"):
        modes[field(k, "name")] = "native"
    for k in field(node, "checks"):
        modes[field(k, "name")] = "native"
    return modes


# ---------------------------------------------------------------- database


def build_database(duckdb):
    con = duckdb.connect(":memory:")
    setup = build_manifest()
    dialect = make_dialect().bind(setup)
    for uid in ("entity.shop.parent", "entity.shop.owner", "entity.shop.child", "entity.shop.node"):
        node = field(setup, "nodes")[uid]
        for sql in dialect.create_table(node, native_modes(node)):
            con.execute(sql)
    con.execute("INSERT INTO main.parent (parent_id, kind) VALUES (1, 'a')")
    con.execute("INSERT INTO main.parent (parent_id, kind) VALUES (2, 'b')")
    con.execute("INSERT INTO main.owner (owner_id) VALUES (7)")
    con.execute("INSERT INTO main.child (parent_id, note, owner_id) VALUES (1, 'x', 7)")
    con.execute("INSERT INTO main.child (parent_id, note, owner_id) VALUES (2, 'y', 7)")
    con.execute("INSERT INTO main.child (parent_id, note, owner_id) VALUES (1, 'z', 7)")
    con.execute("INSERT INTO main.node (node_id, up_id) VALUES (1, NULL)")
    con.execute("INSERT INTO main.node (node_id, up_id) VALUES (2, 1)")
    return con


def introspect(con):
    dialect = make_dialect()
    queries = dialect.introspection_queries(["main"])
    rows = {}
    for qname, sql in queries.items():
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        rows[qname] = [dict(zip(cols, r)) for r in cur.fetchall()]
    return dialect.build_catalog(rows)


def execute_plan(con, p):
    con.execute("BEGIN")
    for step in field(p, "steps"):
        con.execute(field(step, "sql"))
    con.execute("COMMIT")


def child_foreign_keys(con):
    rows = con.execute(
        "SELECT constraint_text FROM duckdb_constraints() "
        "WHERE schema_name = 'main' AND table_name = 'child' "
        "AND constraint_type = 'FOREIGN KEY'"
    ).fetchall()
    return [r[0] for r in rows]


def referenced(text):
    low = text.lower()
    assert "references" in low, text
    return low.split("references", 1)[1]


def child_groups(p):
    groups = migration_planner.group_steps(field(p, "steps"))
    return [g for g in groups if field(g, "unique_id") == "entity.shop.child"]


def assert_fk_violation(duckdb, con, sql):
    with pytest.raises(duckdb.Error) as exc:
        con.execute(sql)
    assert "foreign key" in str(exc.value).lower(), str(exc.value)


# ---------------------------------------------------------------- tests


def test_fk_set_to_test_rebuild_keeps_other_native_fk(duckdb):
    con = build_database(duckdb)
    catalog = introspect(con)
    manifest = build_manifest(fk_child_parent_mode="test")
    p = migration_planner.plan(manifest, catalog, make_dialect())

    groups = migration_planner.group_steps(field(p, "steps"))
    assert len(groups) == 1, [field(g, "description") for g in groups]
    g = groups[0]
    assert field(g, "kind") == "rebuild_table"
    assert field(g, "classification") == "safe"
    assert field(g, "unique_id") == "entity.shop.child"

    execute_plan(con, p)

    fks = child_foreign_keys(con)
    assert len(fks) == 1, fks
    target = referenced(fks[0])
    assert "owner" in target and "parent" not in target, fks[0]

    con.execute("INSERT INTO main.child (parent_id, note, owner_id) VALUES (99, 'w', 7)")
    assert_fk_violation(
        duckdb, con, "INSERT INTO main.child (parent_id, note, owner_id) VALUES (1, 'v', 99)"
    )

    again = migration_planner.plan(manifest, introspect(con), make_dialect())
    assert list(field(again, "steps")) == []


def test_check_added_rebuild_keeps_native_fk_child_parent(duckdb):
    con = build_database(duckdb)
    catalog = introspect(con)
    manifest = build_manifest(
        fk_child_parent_mode="native",
        child_checks=[{"name": "ck_child_note", "expression": "note <> ''", "enforcement": "auto"}],
    )
    p = migration_planner.plan(manifest, catalog, make_dialect())

    groups = child_groups(p)
    assert len(groups) == 1, [field(g, "description") for g in groups]
    assert field(groups[0], "kind") == "rebuild_table"

    execute_plan(con, p)

    fks = child_foreign_keys(con)
    assert any("parent" in referenced(t) for t in fks), fks

    assert_fk_violation(
        duckdb, con, "INSERT INTO main.child (parent_id, note, owner_id) VALUES (99, 'w', 7)"
    )

    again = migration_planner.plan(manifest, introspect(con), make_dialect())
    assert list(field(again, "steps")) == []


def test_self_referencing_native_fk_cannot_be_rebuilt(duckdb):
    con = build_database(duckdb)
    catalog = introspect(con)
    manifest = build_manifest(
        fk_child_parent_mode="native",
        node_checks=[{"name": "ck_node_pos", "expression": "node_id > 0", "enforcement": "auto"}],
    )
    with pytest.raises(migration_planner.PlanError) as exc:
        migration_planner.plan(manifest, catalog, make_dialect())
    messages = list(exc.value.messages)
    expected = (
        "main.node: cannot rebuild on duckdb: the foreign key fk_node_up references "
        "its own table, and DuckDB can't keep such a key through a rebuild; "
        "set its enforcement to test"
    )
    assert expected in messages, messages