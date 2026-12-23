# hotdocs-criterion: sha256:8d311ae582adefcde048078e48a57c0bd0776e9dc5581067b77ef1ff0fc45eba
import copy
import importlib.util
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


def _gen_candidates():
    seen = []
    try:
        for p in Path(migration_planner.__file__).resolve().parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
    except Exception:
        pass
    for p in [Path(__file__).resolve()] + list(Path(__file__).resolve().parents):
        g = p / "gen"
        if g.is_dir() and g not in seen:
            seen.append(g)
    g = Path(os.getcwd()) / "gen"
    if g.is_dir() and g not in seen:
        seen.append(g)
    return seen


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


_LOADED = {}


def load_dep(slug):
    if slug in _LOADED:
        return _LOADED[slug]
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    if path is None:
        raise AssertionError("cannot find dependency " + slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                _LOADED[slug] = existing
                return existing
        except Exception:
            pass
    mod = load_module(str(path), module_name)
    _LOADED[slug] = mod
    return mod


def manifest_types():
    return load_dep("manifest-types")


def dialect_core():
    return load_dep("dialect-core")


def _is_dialect(d):
    return d is not None and hasattr(d, "create_table") and hasattr(d, "build_catalog")


def get_duckdb_dialect():
    reg = load_dep("dialect-registry")
    names = ("get_dialect", "dialect_for", "load_dialect", "make_dialect",
             "resolve_dialect", "dialect_for_adapter", "for_adapter", "dialect",
             "dialect_for_target", "get")
    args_list = (("duckdb",), ({"type": "duckdb"},))
    last = None
    for name in names:
        fn = getattr(reg, name, None)
        if not callable(fn):
            continue
        for args in args_list:
            try:
                d = fn(*args)
            except Exception as e:
                last = e
                continue
            if isinstance(d, type):
                try:
                    d = d()
                except Exception as e:
                    last = e
                    continue
            if _is_dialect(d):
                return d
    for attr in ("DIALECTS", "REGISTRY", "dialects", "registry"):
        mapping = getattr(reg, attr, None)
        if isinstance(mapping, dict) and "duckdb" in mapping:
            d = mapping["duckdb"]
            try:
                if isinstance(d, type) or (callable(d) and not _is_dialect(d)):
                    d = d()
            except Exception as e:
                last = e
                continue
            if _is_dialect(d):
                return d
    raise AssertionError("could not obtain duckdb dialect from dialect-registry: %r" % (last,))


def col(name, type_, nullable=True, identity=False):
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": identity, "description": "", "classification": None,
            "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None}


def node(name, columns, pk, fks=(), indexes=()):
    return {"unique_id": "entity.shop." + name, "resource_type": "entity",
            "package": "shop", "name": name, "database": None, "schema": "main",
            "source_name": None, "description": "", "subject_area": None,
            "tags": [], "owner": None, "meta": {}, "columns": columns,
            "primary_key": {"name": "pk_" + name, "columns": [pk], "enforcement": "auto"},
            "unique_keys": [], "foreign_keys": list(fks), "checks": [],
            "indexes": list(indexes), "physical": {}, "grants": [],
            "renamed_from": None, "original_file_path": "models/" + name + ".yml"}


def fk(name, cols, ref, ref_cols, enforcement):
    return {"name": name, "columns": cols, "ref_unique_id": ref,
            "referenced_columns": ref_cols, "on_delete": "no_action",
            "on_update": "no_action", "cardinality": "many_to_one",
            "optional": False, "enforcement": enforcement}


def base_manifest_dict():
    parent = node("parent", [col("parent_id", "bigint", nullable=False),
                             col("kind", "string(40)")], "parent_id")
    child = node("child", [col("child_id", "bigint", nullable=False, identity=True),
                           col("parent_id", "bigint"), col("note", "string(40)")],
                 "child_id",
                 fks=[fk("fk_child_parent", ["parent_id"], "entity.shop.parent",
                         ["parent_id"], "native")],
                 indexes=[{"name": "ix_child_note", "columns": ["note"], "unique": False}])
    nd = node("node", [col("node_id", "bigint", nullable=False), col("up_id", "bigint")],
              "node_id",
              fks=[fk("fk_node_up", ["up_id"], "entity.shop.node", ["node_id"], "native")])
    return {"metadata": manifest_types().new_metadata(), "project_name": "shop",
            "target_name": "dev", "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.shop.parent": parent, "entity.shop.child": child,
                      "entity.shop.node": nd}}


def to_manifest(d):
    return manifest_types().manifest_from_dict(copy.deepcopy(d))


def setup_db():
    dialect = get_duckdb_dialect()
    m = to_manifest(base_manifest_dict())
    dialect.bind(m)
    con = duckdb.connect(":memory:")
    nodes = field(m, "nodes")
    for uid in ("entity.shop.parent", "entity.shop.child", "entity.shop.node"):
        n = nodes[uid]
        modes = field(dialect_core().resolve_enforcement(n, dialect.capabilities), "modes")
        for stmt in dialect.create_table(n, modes, indexes=False):
            con.execute(stmt)
        for i in field(n, "indexes"):
            for stmt in dialect.create_index(n, i):
                con.execute(stmt)
    con.execute("INSERT INTO main.parent (parent_id, kind) VALUES (1, 'a')")
    con.execute("INSERT INTO main.parent (parent_id, kind) VALUES (2, 'b')")
    con.execute("INSERT INTO main.child (parent_id, note) VALUES (1, 'x')")
    con.execute("INSERT INTO main.child (parent_id, note) VALUES (2, 'y')")
    con.execute("INSERT INTO main.child (parent_id, note) VALUES (1, 'z')")
    con.execute("INSERT INTO main.node (node_id, up_id) VALUES (1, NULL)")
    con.execute("INSERT INTO main.node (node_id, up_id) VALUES (2, 1)")
    return con


def introspect(con, dialect):
    queries = dialect.introspection_queries(["main"])
    rows = {}
    for name, sql in queries.items():
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        rows[name] = [dict(zip(cols, r)) for r in cur.fetchall()]
    return dialect.build_catalog(rows)


def run_plan(con, manifest_dict):
    dialect = get_duckdb_dialect()
    catalog = introspect(con, dialect)
    return migration_planner.plan(to_manifest(manifest_dict), catalog, dialect)


def execute_plan(con, p):
    con.execute("BEGIN")
    for step in field(p, "steps"):
        con.execute(field(step, "sql"))
    con.execute("COMMIT")


def steps_for(p, uid, rel):
    return [s for s in field(p, "steps")
            if field(s, "unique_id") == uid or field(s, "relation_key") == rel]


def single_rebuild_group(p, uid, rel):
    ss = steps_for(p, uid, rel)
    assert ss, "no steps for " + rel
    for s in ss:
        assert field(s, "kind") != "drop_constraint"
    groups = migration_planner.group_steps(ss)
    assert len(groups) == 1
    g = groups[0]
    assert field(g, "kind") == "rebuild_table"
    return g


def fk_count(con, table):
    return con.execute(
        "SELECT COUNT(*) FROM duckdb_constraints() WHERE schema_name = 'main' "
        "AND table_name = ? AND constraint_type = 'FOREIGN KEY'", [table]).fetchone()[0]


def set_fk_mode(d, uid, name, mode):
    for f in d["nodes"][uid]["foreign_keys"]:
        if f["name"] == name:
            f["enforcement"] = mode


def test_ac_plan_033_fk_test_mode_rebuilds_child():
    con = setup_db()
    d = base_manifest_dict()
    set_fk_mode(d, "entity.shop.child", "fk_child_parent", "test")
    p = run_plan(con, d)
    g = single_rebuild_group(p, "entity.shop.child", "main.child")
    assert field(g, "classification") == "safe"
    assert ("rebuilding main.child: duckdb can't drop the foreign key fk_child_parent "
            "(parent_id) to main.parent, so the table is recreated without it and every "
            "row is copied") in field(p, "warnings")
    assert field(p, "has_destructive") is False
    execute_plan(con, p)
    ids = [r[0] for r in con.execute("SELECT child_id FROM main.child ORDER BY child_id").fetchall()]
    assert ids == [1, 2, 3]
    assert fk_count(con, "child") == 0
    idx = [r[0] for r in con.execute(
        "SELECT index_name FROM duckdb_indexes() WHERE schema_name = 'main' "
        "AND table_name = 'child'").fetchall()]
    assert "ix_child_note" in idx
    con.execute("INSERT INTO main.child (parent_id, note) VALUES (99, 'w')")
    assert con.execute("SELECT child_id FROM main.child WHERE note = 'w'").fetchone()[0] == 4
    p2 = run_plan(con, d)
    assert list(field(p2, "steps")) == []


def test_ac_plan_033_fk_removed_rebuilds_child():
    con = setup_db()
    d = base_manifest_dict()
    d["nodes"]["entity.shop.child"]["foreign_keys"] = []
    p = run_plan(con, d)
    g = single_rebuild_group(p, "entity.shop.child", "main.child")
    assert field(g, "classification") == "safe"
    prefix = "rebuilding main.child: "
    ws = [w for w in field(p, "warnings") if w.startswith(prefix)]
    assert ws
    reason = ws[0][len(prefix):]
    assert reason.startswith("duckdb can't drop the foreign key ")
    assert "(parent_id) to main.parent" in reason
    execute_plan(con, p)
    assert fk_count(con, "child") == 0


def test_ac_plan_033_self_fk_test_mode_rebuilds_node():
    con = setup_db()
    d = base_manifest_dict()
    set_fk_mode(d, "entity.shop.node", "fk_node_up", "test")
    p = run_plan(con, d)
    g = single_rebuild_group(p, "entity.shop.node", "main.node")
    assert field(g, "classification") == "safe"
    execute_plan(con, p)
    rows = con.execute("SELECT node_id, up_id FROM main.node ORDER BY node_id").fetchall()
    assert [tuple(r) for r in rows] == [(1, None), (2, 1)]
    assert fk_count(con, "node") == 0


def test_ac_plan_033_fk_test_mode_with_dropped_column_is_destructive():
    con = setup_db()
    d = base_manifest_dict()
    set_fk_mode(d, "entity.shop.child", "fk_child_parent", "test")
    cols = d["nodes"]["entity.shop.child"]["columns"]
    d["nodes"]["entity.shop.child"]["columns"] = [c for c in cols if c["name"] != "note"]
    d["nodes"]["entity.shop.child"]["indexes"] = []
    p = run_plan(con, d)
    g = single_rebuild_group(p, "entity.shop.child", "main.child")
    assert field(g, "classification") == "destructive"