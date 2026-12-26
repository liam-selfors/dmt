# hotdocs-criterion: sha256:11a4789b0e70d5c4c040f93f776eb79411ba31250aac02df231b390927dbc7c1
"""CS-REV-003: warehouse import keeps template-like comment text verbatim.

Given, for each of a duckdb target and a postgres target, a schema holding
the table item (id bigint primary key, and note varchar with the default
'{{x}}' and the check note <> '{%'), with the table comment
"Total {{ 7 * 7 }}" and the column comment "a {# b #}" on id,
when "dmt import warehouse --schema <schema> --out models/imported" runs,
then "dmt plan --detailed-exitcode" against the same database,
then the import exits 0, the plan exits 0, and the compiled manifest has
the table description "Total {{ 7 * 7 }}" and the column description
"a {# b #}" exactly.
"""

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


def _load_dmt_cli():
    base = _gen_dir() / "dmt-cli"
    flat = base / "dmt_cli.py"
    path = flat if flat.is_file() else base / "dmt_cli" / "__init__.py"
    if not path.is_file():
        pytest.fail("dmt-cli component not found under " + str(base))
    existing = sys.modules.get("dmt_cli")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_cli")


def _yaml_str(value):
    # A JSON string literal is a valid YAML double-quoted scalar.
    return json.dumps(value)


def _write_project(project_dir, output_lines):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    text = "shop:\n" + "  target: dev\n" + "  outputs:\n" + "    dev:\n"
    for line in output_lines:
        text = text + "      " + line + "\n"
    (project_dir / "profiles.yml").write_text(text, encoding="utf-8")
    (project_dir / "models").mkdir(exist_ok=True)


CREATE_TABLE_SQL = (
    "CREATE TABLE {schema}.item ("
    "id BIGINT PRIMARY KEY, "
    "note VARCHAR DEFAULT '{{x}}', "
    "CHECK (note <> '{%'))"
)


def _create_sql(schema):
    # Plain replace, never str.format, because the SQL holds braces.
    return CREATE_TABLE_SQL.replace("{schema}", schema)


def _comment_table_sql(schema):
    return "COMMENT ON TABLE " + schema + ".item IS 'Total {{ 7 * 7 }}'"


def _comment_column_sql(schema):
    return "COMMENT ON COLUMN " + schema + ".item.id IS 'a {# b #}'"


def _setup_duckdb(project_dir):
    duckdb = pytest.importorskip("duckdb")
    db_path = str((project_dir / "dev.duckdb").resolve())
    schema = "main"
    con = duckdb.connect(database=db_path)
    try:
        con.execute(_create_sql(schema))
        con.execute(_comment_table_sql(schema))
        con.execute(_comment_column_sql(schema))
    finally:
        con.close()
    _write_project(
        project_dir,
        [
            "type: duckdb",
            "path: " + _yaml_str(db_path),
            "schema: " + _yaml_str(schema),
        ],
    )
    return schema, (lambda: None)


def _setup_postgres(project_dir):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_rev003_" + uuid.uuid4().hex[:12]

    def drop():
        c = psycopg.connect(dsn, autocommit=True)
        try:
            c.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            c.close()

    con = psycopg.connect(dsn, autocommit=True)
    try:
        con.execute("CREATE SCHEMA " + schema)
        con.execute(_create_sql(schema))
        con.execute(_comment_table_sql(schema))
        con.execute(_comment_column_sql(schema))
    except Exception:
        con.close()
        drop()
        raise
    con.close()
    _write_project(
        project_dir,
        [
            "type: postgres",
            "dsn: " + _yaml_str(dsn),
            "schema: " + _yaml_str(schema),
        ],
    )
    return schema, drop


def _common(project_dir):
    return ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]


def _find_item_node(manifest):
    nodes = manifest.get("nodes", {}) if isinstance(manifest, dict) else {}
    values = list(nodes.values()) if isinstance(nodes, dict) else list(nodes)
    for node in values:
        if not isinstance(node, dict):
            continue
        if node.get("resource_type", "entity") not in ("entity",):
            continue
        uid = node.get("unique_id", "")
        name = node.get("name", "")
        if str(name).lower() == "item" or str(uid).lower().endswith(".item"):
            return node
    return None


def _column(node, name):
    columns = node.get("columns", {})
    if isinstance(columns, dict):
        for key, col in columns.items():
            col_name = col.get("name", key) if isinstance(col, dict) else key
            if str(col_name).lower() == name:
                return col
        return None
    for col in columns:
        if isinstance(col, dict) and str(col.get("name", "")).lower() == name:
            return col
    return None


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_rev_003_template_like_comments_round_trip(adapter, tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    if adapter == "duckdb":
        schema, cleanup = _setup_duckdb(project_dir)
    else:
        schema, cleanup = _setup_postgres(project_dir)

    try:
        dmt_cli = _load_dmt_cli()

        import_code = dmt_cli.main(
            ["import", "warehouse", "--schema", schema, "--out", "models/imported"]
            + _common(project_dir)
        )
        import_out = capsys.readouterr()
        assert import_code == 0, (
            "import exited " + repr(import_code)
            + "\nstdout:\n" + import_out.out + "\nstderr:\n" + import_out.err
        )

        imported = list((project_dir / "models" / "imported").rglob("*.yml"))
        assert imported, "import wrote no model files"

        plan_code = dmt_cli.main(["plan", "--detailed-exitcode"] + _common(project_dir))
        plan_out = capsys.readouterr()
        assert plan_code == 0, (
            "plan exited " + repr(plan_code)
            + "\nstdout:\n" + plan_out.out + "\nstderr:\n" + plan_out.err
        )

        manifest_path = project_dir / "target" / "manifest.json"
        if not manifest_path.is_file():
            compile_code = dmt_cli.main(["compile"] + _common(project_dir))
            compile_out = capsys.readouterr()
            assert compile_code == 0, (
                "compile exited " + repr(compile_code)
                + "\nstdout:\n" + compile_out.out + "\nstderr:\n" + compile_out.err
            )
        assert manifest_path.is_file(), "no compiled manifest at " + str(manifest_path)

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        node = _find_item_node(manifest)
        assert node is not None, "manifest has no entity item"

        assert node.get("description") == TABLE_COMMENT, (
            "table description is " + repr(node.get("description"))
        )

        id_col = _column(node, "id")
        assert id_col is not None, "entity item has no column id"
        assert id_col.get("description") == COLUMN_COMMENT, (
            "column description is " + repr(id_col.get("description"))
        )
    finally:
        cleanup()