# hotdocs-criterion: sha256:931a38d652e53905ed499097d85f184fcc8fd2ea60f512a8dedf0496e41e80b4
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


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def get_opt(value, name, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def load_dmt_cli():
    gen = next(p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "dmt-cli"
    path = base / "dmt_cli.py" if (base / "dmt_cli.py").is_file() else base / "dmt_cli" / "__init__.py"
    if "dmt_cli" in sys.modules:
        existing = sys.modules["dmt_cli"]
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_cli")


def sql_literal(text):
    return "'" + text.replace("'", "''") + "'"


def create_statements(qualified_table):
    return [
        "CREATE TABLE " + qualified_table + " ("
        + "id BIGINT PRIMARY KEY, "
        + "note VARCHAR DEFAULT " + sql_literal("{{x}}") + " "
        + "CHECK (note <> " + sql_literal("{%") + "))",
        "COMMENT ON TABLE " + qualified_table + " IS " + sql_literal(TABLE_COMMENT),
        "COMMENT ON COLUMN " + qualified_table + ".id IS " + sql_literal(COLUMN_COMMENT),
    ]


def write_project(project_dir, output):
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    profiles = {"shop": {"target": "dev", "outputs": {"dev": output}}}
    # JSON is valid YAML; json.dumps safely quotes paths and DSNs.
    (project_dir / "profiles.yml").write_text(json.dumps(profiles, indent=2) + "\n")


def common_args(project_dir):
    return ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]


def find_item_node(manifest):
    nodes = get_opt(manifest, "nodes")
    assert nodes is not None, "manifest has no nodes: " + repr(manifest)[:2000]
    candidates = list(nodes.values()) if isinstance(nodes, dict) else list(nodes)
    for node in candidates:
        uid = get_opt(node, "unique_id", "") or ""
        name = get_opt(node, "name", "") or ""
        if (name == "item" or uid.endswith(".item")) and (
            uid.startswith("entity.") or get_opt(node, "resource_type", "entity") == "entity"
        ):
            return node
    raise AssertionError("no entity node 'item' in manifest: " + repr(list(nodes))[:2000])


def find_column(node, column_name):
    columns = field(node, "columns")
    if isinstance(columns, dict):
        if column_name in columns:
            return columns[column_name]
        values = list(columns.values())
    else:
        values = list(columns)
    for col in values:
        if get_opt(col, "name") == column_name:
            return col
    raise AssertionError("no column " + repr(column_name) + " in " + repr(columns)[:2000])


def run_scenario(project_dir, schema, capsys):
    dmt_cli = load_dmt_cli()

    import_code = interop_task.main(
        ["import", "warehouse", "--schema", schema, "--out", "models/imported"]
        + common_args(project_dir)
    )
    out = capsys.readouterr()
    assert import_code == 0, "import exited " + repr(import_code) + "\n" + out.out + out.err

    written = list((project_dir / "models" / "imported").rglob("*.yml"))
    assert written, "import wrote no model files"

    plan_code = dmt_cli.main(["plan", "--detailed-exitcode"] + common_args(project_dir))
    out = capsys.readouterr()
    assert plan_code == 0, "plan exited " + repr(plan_code) + "\n" + out.out + out.err

    manifest_path = project_dir / "target" / "manifest.json"
    if not manifest_path.is_file():
        compile_code = dmt_cli.main(["compile"] + common_args(project_dir))
        out = capsys.readouterr()
        assert compile_code == 0, "compile exited " + repr(compile_code) + "\n" + out.out + out.err
    assert manifest_path.is_file(), "no target/manifest.json"

    manifest = json.loads(manifest_path.read_text())
    node = find_item_node(manifest)
    assert field(node, "description") == TABLE_COMMENT
    id_col = find_column(node, "id")
    assert field(id_col, "description") == COLUMN_COMMENT


def test_cs_rev_003_duckdb(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = project_dir / "dev.duckdb"

    con = duckdb.connect(database=str(db_path))
    try:
        for stmt in create_statements("main.item"):
            con.execute(stmt)
    finally:
        con.close()

    write_project(project_dir, {"type": "duckdb", "path": str(db_path), "schema": "main"})
    run_scenario(project_dir, "main", capsys)


def test_cs_rev_003_postgres(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_rev003_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    con = psycopg.connect(dsn, autocommit=True)
    try:
        con.execute("CREATE SCHEMA " + schema)
        for stmt in create_statements(schema + ".item"):
            con.execute(stmt)
    finally:
        con.close()

    try:
        write_project(project_dir, {"type": "postgres", "dsn": dsn, "schema": schema})
        run_scenario(project_dir, schema, capsys)
    finally:
        con = psycopg.connect(dsn, autocommit=True)
        try:
            con.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            con.close()