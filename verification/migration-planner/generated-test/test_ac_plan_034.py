# hotdocs-criterion: sha256:c45be74e6e343eb9f5caa37046cd66fc2b4bcc4598a987f59ce3f24e5193eae6
"""AC-PLAN-034: duckdb rebuilds keep native foreign keys, drop test-mode
ones, and a self-referencing native foreign key makes the rebuild fail."""

import importlib.util
import inspect
import os
import re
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


_LOADED = {}


def load_dep(slug):
    if slug in _LOADED:
        return _LOADED[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        _LOADED[slug] = existing
        return existing
    path = _dep_path(slug)
    if path is None:
        raise AssertionError("cannot find dependency " + slug)
    module = load_module(str(path), module_name)
    _LOADED[slug] = module
    return module


@pytest.fixture
def duckdb():
    return pytest.importorskip("duckdb")


def _is_duckdb_dialect(obj):
    return (
        getattr(obj, "name", None) == "duckdb"
        and hasattr(obj, "rebuild_table")
        and hasattr(obj, "build_catalog")
        and hasattr(obj, "introspection_queries")
    )


def make_dialect():
    dialect_duckdb = load_dep("dialect-duckdb")
    for attr in ("dialect", "get_dialect", "make_dialect", "create_dialect",
                 "DuckDBDialect", "DuckdbDialect", "DuckDialect", "Dialect"):
        factory = getattr(dialect_duckdb, attr, None)
        if factory is None or not callable(factory):
            continue
        try:
            d = factory()
        except TypeError:
            continue
        if _is_duckdb_dialect(d):
            return d
    for _, obj in inspect.getmembers(dialect_duckdb, inspect.isclass):
        if getattr(obj, "name", None) == "duckdb" and hasattr(obj, "rebuild_table"):
            try:
                d = obj()
            except TypeError:
                continue
            if _is_duckdb_dialect(d):
                return d
    raise AssertionError("no duckdb dialect found in dialect_duckdb")


# ---------------------------------------------------------------- manifests

def col(name, type_, *, nullable=True, identity=False):
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": identity, "description": "", "classification": None,
            "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None}


def pk(name, cols):
    return {"name": name, "columns": list(cols), "enforcement": "native"}


def fk(name, cols, ref, ref_cols, enforcement="native"):
    return {"name": name, "columns": list(cols), "ref_unique_id": ref,
            "referenced_columns": list(ref_cols), "on_delete": "no_action",
            "on_update": "no_action", "cardinality": "many_to_one",
            "optional": False, "enforcement": enforcement}


def entity(name, columns, *, primary_key=None, foreign_keys=(), checks=(), indexes=()):
    return {"unique_id": "entity.shop." + name, "resource_type": "entity",
            "package": "shop", "name": name, "database": None, "schema": "main",
            "source_name": None, "description": "", "subject_area": None,
            "tags": [], "owner": None, "meta": {}, "columns": columns,
            "primary_key": primary_key, "unique_keys": [],
            "foreign_keys": list(foreign_keys), "checks": list(checks),
            "indexes": list(indexes), "physical": {}, "grants": [],
            "renamed_from": None, "original_file_path": "models/" + name + ".yml"}


def build_manifest(*, parent_fk_mode="native", child_check=False, node_check=False):
    manifest_types = load_dep("manifest-types")
    owner = entity("owner", [col("owner_id", "bigint", nullable=False)],
                   primary_key=pk("pk_owner", ["owner_id"]))
    parent = entity("parent",
                    [col("parent_id", "bigint", nullable=False), col("kind", "string(40)")],
                    primary_key=pk("pk_parent", ["parent_id"]))
    child_checks = []
    if child_check:
        child_checks.append({"name": "ck_child_note", "expression": "note <> ''",
                             "enforcement": "native"})
    child = entity(
        "child",
        [col("child_id", "bigint", nullable=False, identity=True),
         col("parent_id", "bigint"), col("note", "string(40)"),
         col("owner_id", "bigint")],
        primary_key=pk("pk_child", ["child_id"]),
        foreign_keys=[
            fk("fk_child_parent", ["parent_id"], "entity.shop.parent", ["parent_id"],
               parent_fk_mode),
            fk("fk_child_owner", ["owner_id"], "entity.shop.owner", ["owner_id"]),
        ],
        checks=child_checks,
        indexes=[{"name": "ix_child_note", "columns": ["note"], "unique": False}],
    )
    node_checks = []
    if node_check:
        node_checks.append({"name": "ck_node_pos", "expression": "node_id > 0",
                            "enforcement": "native"})
    node = entity("node",
                  [col("node_id", "bigint", nullable=False), col("up_id", "bigint")],
                  primary_key=pk("pk_node", ["node_id"]),
                  foreign_keys=[fk("fk_node_up", ["up_id"], "entity.shop.node", ["node_id"])],
                  checks=node_checks)
    nodes = {}
    for n in (owner, parent, child, node):
        nodes[n["unique_id"]] = n
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    })


# ---------------------------------------------------------------- database

def all_native_modes(node):
    modes = {}
    if field(node, "primary_key") is not None:
        modes[field(field(node, "primary_key"), "name")] = "native"
    for k in field(node, "unique_keys"):
        modes[field(k, "name")] = "native"
    for k in field(node, "foreign_keys"):
        modes[field(k, "name")] = "native"
    for k in field(node, "checks"):
        modes[field(k, "name")] = "native"
    return modes


def make_database(duckdb):
    con = duckdb.connect(":memory:")
    initial = build_manifest()
    d = make_dialect()
    d.bind(initial)
    nodes = field(initial, "nodes")
    for name in ("owner", "parent", "child", "node"):
        n = nodes["entity.shop." + name]
        for sql in d.create_table(n, all_native_modes(n)):
            con.execute(sql)
    con.execute("INSERT INTO main.owner (owner_id) VALUES (7)")
    con.execute("INSERT INTO main.parent (parent_id, kind) VALUES (1, 'a'), (2, 'b')")
    con.execute("INSERT INTO main.child (parent_id, note, owner_id) VALUES (1, 'x', 7)")
    con.execute("INSERT INTO main.child (parent_id, note, owner_id) VALUES (2, 'y', 7)")
    con.execute("INSERT INTO main.child (parent_id, note, owner_id) VALUES (1, 'z', 7)")
    con.execute("INSERT INTO main.node (node_id, up_id) VALUES (1, NULL)")
    con.execute("INSERT INTO main.node (node_id, up_id) VALUES (2, 1)")
    return con


def introspect(con):
    d = make_dialect()
    queries = d.introspection_queries(["main"])
    rows = {}
    for name, sql in queries.items():
        cur = con.execute(sql)
        cols = [c[0] for c in cur.description]
        rows[name] = [dict(zip(cols, r)) for r in cur.fetchall()]
    return d.build_catalog(rows)


def run_plan(con, manifest):
    return migration_planner.plan(manifest, introspect(con), make_dialect())


def execute(con, p):
    con.execute("BEGIN")
    for step in field(p, "steps"):
        con.execute(field(step, "sql"))
    con.execute("COMMIT")


def child_steps(p):
    return [s for s in field(p, "steps") if field(s, "unique_id") == "entity.shop.child"]


def child_fk_texts(con):
    rows = con.execute(
        "SELECT constraint_text FROM duckdb_constraints() "
        "WHERE schema_name = 'main' AND table_name = 'child' "
        "AND constraint_type = 'FOREIGN KEY'"
    ).fetchall()
    return [r[0] for r in rows]


def references(text, table):
    return re.search(r'references\s+"?(main"?\.)?"?' + table + r'\b', text, re.I) is not None


def assert_fk_violation(duckdb, con, sql):
    with pytest.raises(duckdb.Error) as info:
        con.execute(sql)
    assert "foreign key" in str(info.value).lower()


def assert_one_rebuild(steps):
    assert steps, "expected rebuild steps for child"
    for s in steps:
        assert field(s, "kind") == "rebuild_table"
    groups = migration_planner.group_steps(steps)
    assert len(groups) == 1


# ---------------------------------------------------------------- tests

def test_test_mode_fk_rebuild_keeps_only_owner_key(duckdb):
    con = make_database(duckdb)
    manifest = build_manifest(parent_fk_mode="test")
    p = run_plan(con, manifest)
    steps = child_steps(p)
    assert_one_rebuild(steps)
    for s in steps:
        assert field(s, "classification") == "safe"

    execute(con, p)

    texts = child_fk_texts(con)
    assert len(texts) == 1, texts
    assert references(texts[0], "owner"), texts[0]

    con.execute("INSERT INTO main.child (parent_id, note, owner_id) VALUES (99, 'q', 7)")
    assert_fk_violation(
        duckdb, con,
        "INSERT INTO main.child (parent_id, note, owner_id) VALUES (1, 'r', 99)")

    again = run_plan(con, manifest)
    assert list(field(again, "steps")) == []


def test_check_added_rebuild_keeps_native_parent_key(duckdb):
    con = make_database(duckdb)
    manifest = build_manifest(child_check=True)
    p = run_plan(con, manifest)
    steps = child_steps(p)
    assert_one_rebuild(steps)

    execute(con, p)

    texts = child_fk_texts(con)
    assert any(references(t, "parent") for t in texts), texts

    assert_fk_violation(
        duckdb, con,
        "INSERT INTO main.child (parent_id, note, owner_id) VALUES (99, 'q', 7)")

    again = run_plan(con, manifest)
    assert list(field(again, "steps")) == []


def test_self_referencing_native_fk_cannot_be_rebuilt(duckdb):
    con = make_database(duckdb)
    manifest = build_manifest(node_check=True)
    with pytest.raises(migration_planner.PlanError) as info:
        run_plan(con, manifest)
    messages = list(field(info.value, "messages"))
    expected = ("main.node: cannot rebuild on duckdb: the foreign key fk_node_up "
                "references its own table, and DuckDB can't keep such a key through "
                "a rebuild; set its enforcement to test")
    assert expected in messages, messages