# hotdocs-criterion: sha256:de02fd5711d44f42241bbc56e7e300d74908c2f01c6851ab069c021bf0c3d130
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


def _load_cli():
    gen = _gen_dir()
    base = gen / "dmt-cli"
    module_name = "dmt_cli"
    if (base / (module_name + ".py")).is_file():
        path = base / (module_name + ".py")
    else:
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _write_project(project_dir, output_yaml_lines):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    text = "shop:\n" + "  target: dev\n" + "  outputs:\n" + "    dev:\n"
    for line in output_yaml_lines:
        text = text + "      " + line + "\n"
    (project_dir / "profiles.yml").write_text(text)


def _setup_duckdb(project_dir):
    duckdb = pytest.importorskip("duckdb")
    db_path = str(project_dir / "dev.duckdb")
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "CREATE TABLE main.item ("
            + "id BIGINT PRIMARY KEY, "
            + "note VARCHAR DEFAULT '{{x}}', "
            + "CHECK (note <> '{%'))"
        )
        con.execute("COMMENT ON TABLE main.item IS 'Total {{ 7 * 7 }}'")
        con.execute("COMMENT ON COLUMN main.item.id IS 'a {# b #}'")
    finally:
        con.close()
    _write_project(
        project_dir,
        [
            "type: duckdb",
            "path: " + repr(db_path),
            "schema: main",
        ],
    )
    return "main", None


def _setup_postgres(project_dir):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_rev003_" + uuid.uuid4().hex[:10]
    con = psycopg.connect(dsn, autocommit=True)
    try:
        con.execute("CREATE SCHEMA " + schema)
        con.execute(
            "CREATE TABLE " + schema + ".item ("
            + "id bigint PRIMARY KEY, "
            + "note varchar DEFAULT '{{x}}', "
            + "CHECK (note <> '{%'))"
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
        project_dir,
        [
            "type: postgres",
            "dsn: " + repr(dsn),
            "schema: " + repr(schema),
        ],
    )
    return schema, cleanup


def _find_item_node(manifest):
    nodes = manifest.get("nodes", manifest)
    values = nodes.values() if isinstance(nodes, dict) else nodes
    for node in values:
        if not isinstance(node, dict):
            continue
        uid = str(node.get("unique_id", ""))
        name = str(node.get("name", ""))
        if name.lower() == "item" and (
            uid.startswith("entity.") or node.get("resource_type") in (None, "entity")
        ):
            return node
    raise AssertionError("no entity item in manifest: " + json.dumps(manifest)[:2000])


def _find_column(node, column_name):
    columns = node.get("columns")
    if isinstance(columns, dict):
        for key, col in columns.items():
            name = col.get("name", key) if isinstance(col, dict) else key
            if str(name).lower() == column_name:
                return col
    else:
        for col in columns or []:
            if str(field(col, "name")).lower() == column_name:
                return col
    raise AssertionError("no column " + column_name + " in " + json.dumps(node)[:2000])


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_rev_003_template_like_comments_round_trip(adapter, tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    if adapter == "duckdb":
        schema, cleanup = _setup_duckdb(project_dir)
    else:
        schema, cleanup = _setup_postgres(project_dir)

    common = ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]
    try:
        rc_import = interop_task.main(
            ["import", "warehouse", "--schema", schema, "--out", "models/imported"]
            + common
        )
        out = capsys.readouterr()
        assert rc_import == 0, out.out + out.err

        cli = _load_cli()
        rc_plan = cli.main(["plan", "--detailed-exitcode"] + common)
        out = capsys.readouterr()
        assert rc_plan == 0, out.out + out.err

        manifest_path = project_dir / "target" / "manifest.json"
        if not manifest_path.is_file():
            rc_compile = cli.main(["compile"] + common)
            out = capsys.readouterr()
            assert rc_compile == 0, out.out + out.err
        assert manifest_path.is_file()

        manifest = json.loads(manifest_path.read_text())
        node = _find_item_node(manifest)
        assert node.get("description") == TABLE_COMMENT
        id_col = _find_column(node, "id")
        assert field(id_col, "description") == COLUMN_COMMENT
    finally:
        if cleanup is not None:
            cleanup()