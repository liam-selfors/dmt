# hotdocs-criterion: sha256:206ec9779046e42081332f9b2b5784b75d91912dc3b201e15b567091de3d388e
"""CS-REV-003: warehouse import keeps template-like text in comments verbatim.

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
    existing = sys.modules.get("dmt_cli")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "dmt_cli")


def _write_project(project, output_lines):
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    text = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
    )
    for line in output_lines:
        text = text + "      " + line + "\n"
    (project / "profiles.yml").write_text(text, encoding="utf-8")
    (project / "models").mkdir(exist_ok=True)


CREATE_TABLE_SQL_DUCKDB = (
    "CREATE TABLE main.item ("
    "id BIGINT PRIMARY KEY, "
    "note VARCHAR DEFAULT '{{x}}', "
    "CHECK (note <> '{%'))"
)


def _setup_duckdb(project):
    duckdb = pytest.importorskip("duckdb")
    db_path = str(project / "dev.duckdb")
    con = duckdb.connect(database=db_path)
    try:
        con.execute(CREATE_TABLE_SQL_DUCKDB)
        con.execute("COMMENT ON TABLE main.item IS 'Total {{ 7 * 7 }}'")
        con.execute("COMMENT ON COLUMN main.item.id IS 'a {# b #}'")
    finally:
        con.close()
    _write_project(
        project,
        [
            "type: duckdb",
            "path: " + json.dumps(db_path),
            "schema: main",
        ],
    )
    return "main", (lambda: None)


def _setup_postgres(project):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_rev003_" + uuid.uuid4().hex[:12]
    con = psycopg.connect(dsn, autocommit=True)
    try:
        con.execute("CREATE SCHEMA " + schema)
        con.execute(
            "CREATE TABLE " + schema + ".item ("
            "id BIGINT PRIMARY KEY, "
            "note VARCHAR DEFAULT '{{x}}', "
            "CHECK (note <> '{%'))"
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
        [
            "type: postgres",
            "dsn: " + json.dumps(dsn),
            "schema: " + json.dumps(schema),
        ],
    )
    return schema, cleanup


def _nodes(manifest):
    nodes = manifest.get("nodes", {})
    if isinstance(nodes, dict):
        return list(nodes.items())
    return [(n.get("unique_id"), n) for n in nodes]


def _find_item(manifest):
    for uid, node in _nodes(manifest):
        if not isinstance(node, dict):
            continue
        if uid == "entity.shop.item":
            return node
    for uid, node in _nodes(manifest):
        if not isinstance(node, dict):
            continue
        if node.get("name") == "item" and (
            str(uid or "").startswith("entity.")
            or node.get("resource_type") == "entity"
        ):
            return node
    return None


def _find_column(node, name):
    columns = node.get("columns")
    if isinstance(columns, dict):
        if name in columns:
            return columns[name]
        for key, col in columns.items():
            if isinstance(col, dict) and col.get("name") == name:
                return col
        return None
    for col in columns or []:
        if isinstance(col, dict) and col.get("name") == name:
            return col
    return None


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_rev_003_import_keeps_template_like_text(adapter, tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)

    if adapter == "duckdb":
        schema, cleanup = _setup_duckdb(project)
    else:
        schema, cleanup = _setup_postgres(project)

    try:
        common = ["--project-dir", str(project), "--profiles-dir", str(project)]

        import_rc = interop_task.main(
            ["import", "warehouse", "--schema", schema, "--out", "models/imported"]
            + common
        )
        assert import_rc == 0, "import exited " + repr(import_rc)

        written = sorted((project / "models" / "imported").rglob("*.yml"))
        assert written, "import wrote no model files"

        dmt_cli = _load_dmt_cli()
        plan_rc = dmt_cli.main(["plan", "--detailed-exitcode"] + common)
        assert plan_rc == 0, "plan --detailed-exitcode exited " + repr(plan_rc)

        manifest_path = project / "target" / "manifest.json"
        if not manifest_path.is_file():
            compile_rc = dmt_cli.main(["compile"] + common)
            assert compile_rc == 0, "compile exited " + repr(compile_rc)
        assert manifest_path.is_file(), "no compiled manifest at target/manifest.json"

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        node = _find_item(manifest)
        assert node is not None, "compiled manifest has no entity item"

        assert node.get("description") == TABLE_COMMENT, (
            "table description is " + repr(node.get("description"))
        )

        id_col = _find_column(node, "id")
        assert id_col is not None, "entity item has no column id"
        assert id_col.get("description") == COLUMN_COMMENT, (
            "column description is " + repr(id_col.get("description"))
        )
    finally:
        cleanup()