# hotdocs-criterion: sha256:b4369307b070e1bdbbd4a98edef970c2d6b645ce1fdbeda6836280cebb979b1a
import copy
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
    found = []
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        if p.name == "gen" and p not in found:
            found.append(p)
        cand = p / "gen"
        if cand.is_dir() and cand not in found:
            found.append(cand)
    cand = Path(os.getcwd()) / "gen"
    if cand.is_dir() and cand not in found:
        found.append(cand)
    return found


def _dep(slug):
    module_name = slug.replace("-", "_")
    tried = []
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        tried.append(str(path))
        if not path.is_file():
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            f = getattr(existing, "__file__", None)
            if f and os.path.realpath(f) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), module_name)
    existing = sys.modules.get(module_name)
    if existing is not None:
        return existing
    raise AssertionError("cannot locate dependency " + slug + "; tried " + repr(tried))


_CACHE = {}


def _duckdb():
    return pytest.importorskip("duckdb")


def _mt():
    if "mt" not in _CACHE:
        _CACHE["mt"] = _dep("manifest-types")
    return _CACHE["mt"]


def _new_duckdb_dialect():
    errors = []
    try:
        registry = _dep("dialect-registry")
    except Exception as e:
        registry = None
        errors.append(repr(e))
    if registry is not None:
        for fname in ("get_dialect", "dialect_for", "load_dialect", "resolve_dialect",
                      "make_dialect", "dialect", "new_dialect", "create_dialect"):
            fn = getattr(registry, fname, None)
            if callable(fn):
                try:
                    d = fn("duckdb")
                except Exception as e:
                    errors.append(fname + ": " + repr(e))
                    continue
                if getattr(d, "name", None) == "duckdb":
                    return d
    try:
        mod = _dep("dialect-duckdb")
    except Exception as e:
        errors.append(repr(e))
        mod = None
    if mod is not None:
        for fname in ("dialect", "DuckDBDialect", "DuckdbDialect", "DuckDialect"):
            fn = getattr(mod, fname, None)
            if callable(fn):
                try:
                    d = fn()
                except Exception as e:
                    errors.append(fname + ": " + repr(e))
                    continue
                if getattr(d, "name", None) == "duckdb":
                    return d
        for v in list(vars(mod).values()):
            if isinstance(v, type) and getattr(v, "name", None) == "duckdb":
                try:
                    return v()
                except Exception as e:
                    errors.append(repr(e))
    raise AssertionError("could not obtain the duckdb dialect: " + "; ".join(errors))


def _column(name, type_, nullable=True, identity=False):
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": identity, "description": "", "classification": None,
            "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None}


def _node(name, columns, pk, fks=(), indexes=()):
    return {"unique_id": "entity.shop." + name, "resource_type": "entity",
            "package": "shop", "name": name, "database": None, "schema": "main",
            "source_name": None, "description": "", "subject_area": None, "tags": [],
            "owner": None, "meta": {}, "columns": columns,
            "primary_key": {"name": "pk_" + name, "columns": [pk], "enforcement": "native"},
            "unique_keys": [], "foreign_keys": list(fks), "checks": [],
            "indexes": list(indexes), "physical": {}, "grants": [],
            "renamed_from": None, "original_file_path": "models/" + name + ".yml"}


def _fk(name, col, ref, refcol, mode="native"):
    return {"name": name, "columns": [col], "ref_unique_id": "entity.shop." + ref,
            "referenced_columns": [refcol], "on_delete": "no_action",
            "on_update": "no_action", "cardinality": "many_to_one",
            "optional": False, "enforcement": mode}


def _manifest_dict():
    parent = _node("parent", [_column("parent_id", "bigint", nullable=False),
                              _column("kind", "string(40)")], "parent_id")
    child = _node("child",
                  [_column("child_id", "bigint", nullable=False, identity=True),
                   _column("parent_id", "bigint"),
                   _column("note", "string(40)")],
                  "child_id",
                  fks=[_fk("fk_child_parent", "parent_id", "parent", "parent_id")],
                  indexes=[{"name": "ix_child_note", "columns": ["note"], "unique": False}])
    node = _node("node", [_column("node_id", "bigint", nullable=False),
                          _column("up_id", "bigint")], "node_id",
                 fks=[_fk("fk_node_up", "up_id", "node", "node_id")])
    return {"metadata": _mt().new_metadata(), "project_name": "shop",
            "target_name": "dev", "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.shop.parent": parent, "entity.shop.child": child,
                      "entity.shop.node": node}}


def _to_manifest(d):
    return _mt().manifest_from_dict(copy.deepcopy(d))


def _rows(con, sql):
    cur = con.execute(sql)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _introspect(con):
    d = _new_duckdb_dialect()
    queries = d.introspection_queries(["main"])
    rows = {name: _rows(con, sql) for name, sql in queries.items()}
    return d.build_catalog(rows)


def _setup():
    duckdb = _duckdb()
    con = duckdb.connect(":memory:")
    setup = _to_manifest(_manifest_dict())
    d = _new_duckdb_dialect()
    d.bind(setup)
    nodes = field(setup, "nodes")
    for uid in ("entity.shop.parent", "entity.shop.child", "entity.shop.node"):
        n = nodes[uid]
        modes = {field(field(n, "primary_key"), "name"): "native"}
        for fk in field(n, "foreign_keys"):
            modes[field(fk, "name")] = "native"
        for sql in d.create_table(n, modes, indexes=False):
            con.execute(sql)
        for ix in field(n, "indexes"):
            for sql in d.create_index(n, ix):
                con.execute(sql)
    con.execute("INSERT INTO main.parent (parent_id, kind) VALUES (1, 'a'), (2, 'b')")
    con.execute("INSERT INTO main.child (parent_id, note) VALUES (1, 'x')")
    con.execute("INSERT INTO main.child (parent_id, note) VALUES (2, 'y')")
    con.execute("INSERT INTO main.child (parent_id, note) VALUES (1, 'z')")
    con.execute("INSERT INTO main.node (node_id, up_id) VALUES (1, NULL)")
    con.execute("INSERT INTO main.node (node_id, up_id) VALUES (2, 1)")
    return con, _introspect(con)


def _find_fk(md, uid, name):
    return next(fk for fk in md["nodes"][uid]["foreign_keys"] if fk["name"] == name)


def _execute(con, p):
    con.execute("BEGIN")
    for step in field(p, "steps"):
        con.execute(field(step, "sql"))
    con.execute("COMMIT")


def _steps_for(p, uid):
    return [s for s in field(p, "steps") if field(s, "unique_id") == uid]


def _fk_count(con, table):
    return con.execute(
        "SELECT COUNT(*) FROM duckdb_constraints() WHERE schema_name = 'main' "
        "AND table_name = ? AND constraint_type = 'FOREIGN KEY'", [table]).fetchone()[0]


def _assert_one_rebuild(p, uid, classification):
    steps = _steps_for(p, uid)
    assert steps, "no steps for " + uid
    for s in steps:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == classification
    groups = migration_planner.group_steps(steps)
    assert len(groups) == 1
    assert field(groups[0], "kind") == "rebuild_table"
    assert field(groups[0], "classification") == classification
    return steps


def test_fk_to_test_mode_rebuilds_child_safely():
    con, catalog = _setup()
    md = _manifest_dict()
    _find_fk(md, "entity.shop.child", "fk_child_parent")["enforcement"] = "test"
    manifest = _to_manifest(md)
    p = migration_planner.plan(manifest, catalog, _new_duckdb_dialect())

    _assert_one_rebuild(p, "entity.shop.child", "safe")
    for s in field(p, "steps"):
        if field(s, "kind") == "drop_constraint":
            assert field(s, "relation_key") != "main.child"
            assert field(s, "unique_id") != "entity.shop.child"
    assert ("rebuilding main.child: duckdb can't drop the foreign key fk_child_parent "
            "(parent_id) to main.parent, so the table is recreated without it and "
            "every row is copied") in list(field(p, "warnings"))
    assert field(p, "has_destructive") is False

    _execute(con, p)

    assert con.execute(
        "SELECT child_id, parent_id, note FROM main.child ORDER BY child_id"
    ).fetchall() == [(1, 1, "x"), (2, 2, "y"), (3, 1, "z")]
    assert _fk_count(con, "child") == 0
    idx = [r[0] for r in con.execute(
        "SELECT index_name FROM duckdb_indexes() WHERE schema_name = 'main' "
        "AND table_name = 'child'").fetchall()]
    assert "ix_child_note" in idx
    con.execute("INSERT INTO main.child (parent_id, note) VALUES (99, 'w')")
    assert con.execute(
        "SELECT child_id FROM main.child WHERE note = 'w'").fetchone()[0] == 4

    again = migration_planner.plan(_to_manifest(md), _introspect(con), _new_duckdb_dialect())
    assert list(field(again, "steps")) == []


def test_fk_removed_rebuilds_child_safely():
    con, catalog = _setup()
    md = _manifest_dict()
    child = md["nodes"]["entity.shop.child"]
    child["foreign_keys"] = [fk for fk in child["foreign_keys"]
                             if fk["name"] != "fk_child_parent"]
    p = migration_planner.plan(_to_manifest(md), catalog, _new_duckdb_dialect())

    _assert_one_rebuild(p, "entity.shop.child", "safe")
    prefix = "rebuilding main.child: "
    reasons = [w[len(prefix):] for w in field(p, "warnings") if w.startswith(prefix)]
    assert reasons, list(field(p, "warnings"))
    assert any(r.startswith("duckdb can't drop the foreign key ")
               and "(parent_id) to main.parent" in r for r in reasons), reasons

    _execute(con, p)
    assert _fk_count(con, "child") == 0


def test_self_fk_to_test_mode_rebuilds_node_safely():
    con, catalog = _setup()
    md = _manifest_dict()
    _find_fk(md, "entity.shop.node", "fk_node_up")["enforcement"] = "test"
    p = migration_planner.plan(_to_manifest(md), catalog, _new_duckdb_dialect())

    _assert_one_rebuild(p, "entity.shop.node", "safe")
    _execute(con, p)
    assert con.execute(
        "SELECT node_id, up_id FROM main.node ORDER BY node_id"
    ).fetchall() == [(1, None), (2, 1)]
    assert _fk_count(con, "node") == 0


def test_fk_test_mode_and_dropped_column_is_destructive_rebuild():
    con, catalog = _setup()
    md = _manifest_dict()
    _find_fk(md, "entity.shop.child", "fk_child_parent")["enforcement"] = "test"
    child = md["nodes"]["entity.shop.child"]
    child["columns"] = [c for c in child["columns"] if c["name"] != "note"]
    child["indexes"] = []
    p = migration_planner.plan(_to_manifest(md), catalog, _new_duckdb_dialect())

    _assert_one_rebuild(p, "entity.shop.child", "destructive")