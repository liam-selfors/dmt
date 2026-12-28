# hotdocs-criterion: sha256:858fdc345cebf240ad7117aca548c81ac85920de008d5caa1785c0c2587ef041
"""CS-REV-009: a hand-made duckdb schema with an enum, a uuid default, an
interval column, a check, an expression index, a generated column and a
view imports with exactly four "warning: skipped" lines, compiles, and
plans with no changes; the enum column becomes a string with accepted
values and its default, the check on kind becomes accepted values, and
orders has no checks (liam-selfors/dmt#80)."""

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

import catalog_introspector
import connectors
import ddl_importer
import diff_engine
import interop_task
import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def maybe(value, name, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _gen_dir():
    return next(
        p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen"
    )


def _load_component(slug):
    module_name = slug.replace("-", "_")
    if module_name in sys.modules and getattr(sys.modules[module_name], "main", None):
        return sys.modules[module_name]
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    if flat.is_file():
        return load_module(str(flat), module_name)
    if pkg.is_file():
        return load_module(str(pkg), module_name)
    return None


def _main_for(verb):
    cli = _load_component("dmt-cli")
    if cli is not None:
        return cli.main
    fallback = {"compile": "compile-task", "plan": "plan-task"}[verb]
    mod = _load_component(fallback)
    if mod is None:
        pytest.skip("no component found that owns the verb " + verb)
    return mod.main


def _write_project(project):
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    return db_path


def _make_schema(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path)
    try:
        con.execute("CREATE TYPE order_status AS ENUM ('new', 'paid')")
        con.execute(
            "CREATE TABLE orders ("
            "id INTEGER PRIMARY KEY, "
            "status order_status NOT NULL DEFAULT 'new', "
            "token UUID DEFAULT gen_random_uuid(), "
            "waited INTERVAL, "
            "note VARCHAR, "
            "kind VARCHAR CHECK (kind IN ('web', 'shop')))"
        )
        con.execute("CREATE INDEX ix_lower ON orders (lower(note))")
        con.execute(
            "CREATE TABLE product ("
            "sku VARCHAR PRIMARY KEY, "
            "price INTEGER, "
            "twice INTEGER GENERATED ALWAYS AS (price * 2))"
        )
        con.execute(
            "CREATE VIEW open_orders AS SELECT * FROM orders WHERE status <> 'paid'"
        )
    finally:
        con.close()


def _common(project):
    return ["--project-dir", str(project), "--profiles-dir", str(project)]


def _nodes(manifest):
    nodes = maybe(manifest, "nodes", {})
    if isinstance(nodes, dict):
        return list(nodes.values())
    return list(nodes)


def _columns(node):
    cols = maybe(node, "columns", []) or []
    if isinstance(cols, dict):
        out = []
        for name, col in cols.items():
            if isinstance(col, dict) and "name" not in col:
                col = dict(col)
                col["name"] = name
            out.append(col)
        return out
    return list(cols)


def _column(node, name):
    for col in _columns(node):
        if str(maybe(col, "name", "")).lower() == name:
            return col
    raise AssertionError("column " + name + " not found in orders")


def _default_text(value):
    if isinstance(value, dict):
        for key in ("sql", "value", "expression"):
            if key in value:
                value = value[key]
                break
    assert value is not None, "status has no default"
    text = str(value).strip()
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        text = text[1:-1]
    return text


def test_cs_rev_009_duckdb_import_enum_check_and_skips(tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    db_path = _write_project(project)
    _make_schema(db_path)

    capsys.readouterr()
    rc_import = interop_task.main(
        ["import", "warehouse", "--schema", "main", "--out", "models"]
        + _common(project)
    )
    import_out = capsys.readouterr()
    assert rc_import == 0, (
        "import exited " + repr(rc_import) + "\nstdout:\n" + import_out.out
        + "\nstderr:\n" + import_out.err
    )

    skipped = [
        line for line in import_out.err.splitlines()
        if line.startswith("warning: skipped")
    ]
    assert len(skipped) == 4, "expected four skipped warnings, got:\n" + "\n".join(skipped)
    for name in ("waited", "twice", "ix_lower", "open_orders"):
        hits = [line for line in skipped if name in line]
        assert len(hits) == 1, (
            "expected exactly one skipped line naming " + name + ", got:\n"
            + "\n".join(skipped)
        )

    compile_main = _main_for("compile")
    rc_compile = compile_main(["compile"] + _common(project))
    compile_out = capsys.readouterr()
    assert rc_compile == 0, (
        "compile exited " + repr(rc_compile) + "\nstdout:\n" + compile_out.out
        + "\nstderr:\n" + compile_out.err
    )

    plan_main = _main_for("plan")
    rc_plan = plan_main(["plan", "--detailed-exitcode"] + _common(project))
    plan_out = capsys.readouterr()
    assert rc_plan == 0, (
        "plan exited " + repr(rc_plan) + "\nstdout:\n" + plan_out.out
        + "\nstderr:\n" + plan_out.err
    )

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no target/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    orders = None
    for node in _nodes(manifest):
        rtype = maybe(node, "resource_type", None) or maybe(node, "kind", None)
        uid = str(maybe(node, "unique_id", ""))
        is_entity = rtype == "entity" or uid.startswith("entity.")
        if is_entity and str(maybe(node, "name", "")).lower() == "orders":
            orders = node
            break
    assert orders is not None, "the compiled manifest has no entity orders"

    status = _column(orders, "status")
    assert field(status, "type") == "string"
    assert list(field(status, "accepted_values") or []) == ["new", "paid"]
    assert _default_text(maybe(status, "default", None)) == "new"

    kind = _column(orders, "kind")
    assert sorted(field(kind, "accepted_values") or []) == ["shop", "web"]

    checks = maybe(orders, "checks", None) or []
    assert list(checks) == [], "orders has checks: " + repr(checks)
    constraints = maybe(orders, "constraints", None) or []
    if isinstance(constraints, dict):
        constraints = list(constraints.values())
    for c in constraints:
        ckind = maybe(c, "kind", None) or maybe(c, "type", None)
        assert ckind != "check", "orders has a check constraint: " + repr(c)