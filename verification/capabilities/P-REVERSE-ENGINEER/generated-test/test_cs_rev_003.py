# hotdocs-criterion: sha256:2ff5592a7177201e2779a70b4d1d34f752b4c5deb12256d20a156a2f10bb9cee
import importlib.util
import json
import os
import sys
import uuid
from pathlib import Path

import pytest

import catalog_introspector
import connectors
import ddl_importer
import diff_engine
import interop_task
import reverse_engineer


TABLE_COMMENT = "Total {{ 7 * 7 }}"
COLUMN_COMMENT = "a {# b #}"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen"
    )


def _load_component(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _plan_main():
    cli = _load_component("dmt-cli")
    if cli is not None:
        return cli.main
    plan = _load_component("plan-task")
    if plan is not None:
        return plan.main
    pytest.fail("neither dmt-cli nor plan-task could be found under gen/")


def _compile_main():
    cli = _load_component("dmt-cli")
    if cli is not None:
        return cli.main
    comp = _load_component("compile-task")
    if comp is not None:
        return comp.main
    pytest.fail("neither dmt-cli nor compile-task could be found under gen/")


def _write_project(project, output_lines):
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    text = "shop:\n  target: dev\n  outputs:\n    dev:\n"
    for line in output_lines:
        text = text + "      " + line + "\n"
    (project / "profiles.yml").write_text(text)
    (project / "models").mkdir(exist_ok=True)


def _setup_duckdb(project):
    duckdb = pytest.importorskip("duckdb")
    db_path = str(project / "dev.duckdb")
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "CREATE TABLE main.item (id BIGINT PRIMARY KEY, "
            "note VARCHAR DEFAULT '{{x}}' CHECK (note <> '{%'))"
        )
        con.execute("COMMENT ON TABLE main.item IS 'Total {{ 7 * 7 }}'")
        con.execute("COMMENT ON COLUMN main.item.id IS 'a {# b #}'")
    finally:
        con.close()
    _write_project(
        project,
        ["type: duckdb", "path: " + repr(db_path), "schema: main"],
    )
    return "main", None


def _setup_postgres(project):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is unset")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_rev003_" + uuid.uuid4().hex[:12]
    con = psycopg.connect(dsn, autocommit=True)
    try:
        con.execute("CREATE SCHEMA " + schema)
        con.execute(
            "CREATE TABLE " + schema + ".item (id bigint PRIMARY KEY, "
            "note varchar DEFAULT '{{x}}' CHECK (note <> '{%'))"
        )
        con.execute(
            "COMMENT ON TABLE " + schema + ".item IS 'Total {{ 7 * 7 }}'"
        )
        con.execute(
            "COMMENT ON COLUMN " + schema + ".item.id IS 'a {# b #}'"
        )
    finally:
        con.close()

    def cleanup():
        c = psycopg.connect(dsn, autocommit=True)
        try:
            c.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            c.close()

    _write_project(
        project,
        ["type: postgres", "dsn: " + repr(dsn), "schema: " + schema],
    )
    return schema, cleanup


def _nodes(manifest):
    nodes = manifest.get("nodes", {}) if isinstance(manifest, dict) else {}
    if isinstance(nodes, dict):
        return list(nodes.items())
    return [(n.get("unique_id"), n) for n in nodes]


def _find_item(manifest):
    for uid, node in _nodes(manifest):
        if not isinstance(node, dict):
            continue
        is_entity = (uid or "").startswith("entity.") or node.get(
            "resource_type"
        ) == "entity"
        if is_entity and str(node.get("name", "")).lower() == "item":
            return node
    return None


def _find_column(node, name):
    cols = node.get("columns", [])
    if isinstance(cols, dict):
        for key, col in cols.items():
            col_name = col.get("name", key) if isinstance(col, dict) else key
            if str(col_name).lower() == name:
                return col
        return None
    for col in cols:
        if isinstance(col, dict) and str(col.get("name", "")).lower() == name:
            return col
    return None


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_rev_003_template_like_comments_round_trip(adapter, tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    if adapter == "duckdb":
        schema, cleanup = _setup_duckdb(project)
    else:
        schema, cleanup = _setup_postgres(project)

    common = ["--project-dir", str(project), "--profiles-dir", str(project)]
    try:
        rc_import = interop_task.main(
            ["import", "warehouse", "--schema", schema, "--out", "models/imported"]
            + common
        )
        out = capsys.readouterr()
        assert rc_import == 0, (
            "import exited " + repr(rc_import) + "\nstdout:\n" + out.out
            + "\nstderr:\n" + out.err
        )
        written = list((project / "models" / "imported").rglob("*.yml"))
        assert written, "import wrote no model files"

        plan_main = _plan_main()
        rc_plan = plan_main(["plan", "--detailed-exitcode"] + common)
        out = capsys.readouterr()
        assert rc_plan == 0, (
            "plan exited " + repr(rc_plan) + "\nstdout:\n" + out.out
            + "\nstderr:\n" + out.err
        )

        manifest_path = project / "target" / "manifest.json"
        if not manifest_path.is_file():
            compile_main = _compile_main()
            rc_compile = compile_main(["compile"] + common)
            out = capsys.readouterr()
            assert rc_compile == 0, (
                "compile exited " + repr(rc_compile) + "\nstdout:\n" + out.out
                + "\nstderr:\n" + out.err
            )
        assert manifest_path.is_file(), "no compiled manifest was written"

        manifest = json.loads(manifest_path.read_text())
        node = _find_item(manifest)
        assert node is not None, "manifest has no entity item"
        assert node.get("description") == TABLE_COMMENT
        id_col = _find_column(node, "id")
        assert id_col is not None, "entity item has no column id"
        assert id_col.get("description") == COLUMN_COMMENT
    finally:
        if cleanup is not None:
            cleanup()