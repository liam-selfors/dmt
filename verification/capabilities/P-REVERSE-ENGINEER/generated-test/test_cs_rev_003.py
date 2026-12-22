# hotdocs-criterion: sha256:83ed2dd6ac4c0ae153e193f61466aa9c0fb7197d1ee0c52ae3cc17b23a8aca75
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


def _cli_main():
    for slug in ("dmt-cli", "plan-task"):
        mod = _load_component(slug)
        if mod is not None and hasattr(mod, "main"):
            return mod.main
    pytest.fail("no component providing the plan verb was found under gen/")


def _common(project_dir):
    return ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]


def _write_project(project_dir, output_lines):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    text = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for key, value in output_lines:
        text = text + "      " + key + ": " + json.dumps(value) + "\n"
    (project_dir / "profiles.yml").write_text(text, encoding="utf-8")
    (project_dir / "models").mkdir(exist_ok=True)


def _setup_duckdb(project_dir):
    duckdb = pytest.importorskip("duckdb")
    db_path = str(project_dir / "dev.duckdb")
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "CREATE TABLE main.item ("
            "id BIGINT PRIMARY KEY, "
            "note VARCHAR DEFAULT '{{x}}', "
            "CHECK (note <> '{%'))"
        )
        con.execute(
            "COMMENT ON TABLE main.item IS '" + TABLE_COMMENT + "'"
        )
        con.execute(
            "COMMENT ON COLUMN main.item.id IS '" + COLUMN_COMMENT + "'"
        )
    finally:
        con.close()
    _write_project(
        project_dir,
        [("type", "duckdb"), ("path", db_path), ("schema", "main")],
    )
    return "main", None


def _setup_postgres(project_dir):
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
            "id bigint PRIMARY KEY, "
            "note varchar DEFAULT '{{x}}', "
            "CHECK (note <> '{%'))"
        )
        con.execute(
            "COMMENT ON TABLE " + schema + ".item IS '" + TABLE_COMMENT + "'"
        )
        con.execute(
            "COMMENT ON COLUMN " + schema + ".item.id IS '" + COLUMN_COMMENT + "'"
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
        [("type", "postgres"), ("dsn", dsn), ("schema", schema)],
    )
    return schema, cleanup


def _iter_nodes(manifest):
    nodes = manifest.get("nodes", {})
    if isinstance(nodes, dict):
        for uid, node in nodes.items():
            yield uid, node
    else:
        for node in nodes:
            yield node.get("unique_id"), node


def _find_item(manifest):
    for uid, node in _iter_nodes(manifest):
        if not isinstance(node, dict):
            continue
        uid = uid or node.get("unique_id") or ""
        if str(uid).startswith("entity.") and node.get("name") == "item":
            return node
    return None


def _find_column(node, name):
    columns = node.get("columns")
    if isinstance(columns, dict):
        if name in columns:
            return columns[name]
        for col in columns.values():
            if isinstance(col, dict) and col.get("name") == name:
                return col
        return None
    for col in columns or []:
        if isinstance(col, dict) and col.get("name") == name:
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
        import_rc = interop_task.main(
            [
                "import",
                "warehouse",
                "--schema",
                schema,
                "--out",
                "models/imported",
            ]
            + _common(project_dir)
        )
        out = capsys.readouterr()
        assert import_rc == 0, (
            "import exited " + repr(import_rc) + "\n" + out.out + out.err
        )

        cli_main = _cli_main()
        plan_rc = cli_main(["plan", "--detailed-exitcode"] + _common(project_dir))
        out = capsys.readouterr()
        assert plan_rc == 0, (
            "plan exited " + repr(plan_rc) + "\n" + out.out + out.err
        )

        manifest_path = project_dir / "target" / "manifest.json"
        if not manifest_path.is_file():
            compile_rc = cli_main(["compile"] + _common(project_dir))
            out = capsys.readouterr()
            assert compile_rc == 0, (
                "compile exited " + repr(compile_rc) + "\n" + out.out + out.err
            )
        assert manifest_path.is_file(), "no compiled manifest was written"

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        item = _find_item(manifest)
        assert item is not None, "compiled manifest has no entity named item"
        assert item.get("description") == TABLE_COMMENT, repr(item.get("description"))

        id_col = _find_column(item, "id")
        assert id_col is not None, "entity item has no column id"
        assert id_col.get("description") == COLUMN_COMMENT, repr(
            id_col.get("description")
        )
    finally:
        if cleanup is not None:
            cleanup()