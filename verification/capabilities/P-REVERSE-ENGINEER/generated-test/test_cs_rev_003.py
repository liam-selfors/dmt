# hotdocs-criterion: sha256:6f5111fec5c513f0cba2d9ac54b47ce97b82bb46fe845f7f16951871a4c14f96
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


def _verb_main(verb):
    cli = _load_component("dmt-cli")
    if cli is not None and hasattr(cli, "main"):
        return cli.main
    owner = {"plan": "plan-task", "compile": "compile-task"}[verb]
    mod = _load_component(owner)
    assert mod is not None, "no component found owning the verb " + verb
    return mod.main


def _run(main, verb_args, project_dir, capsys):
    argv = list(verb_args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = main(argv)
    out = capsys.readouterr()
    return code, out.out + out.err


def _write_project(project_dir, output):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n"
    )
    lines = ["shop:", "  target: dev", "  outputs:", "    dev:"]
    for key, value in output.items():
        lines.append("      " + key + ": " + json.dumps(value))
    (project_dir / "profiles.yml").write_text("\n".join(lines) + "\n")


DUCKDB_STATEMENTS = [
    "CREATE TABLE item (id BIGINT PRIMARY KEY, note VARCHAR DEFAULT '{{x}}' CHECK (note <> '{%'))",
    "COMMENT ON TABLE item IS 'Total {{ 7 * 7 }}'",
    "COMMENT ON COLUMN item.id IS 'a {# b #}'",
]


def _setup_duckdb(project_dir):
    import duckdb

    db_path = str((project_dir / "dev.duckdb").resolve())
    con = duckdb.connect(database=db_path)
    try:
        for stmt in DUCKDB_STATEMENTS:
            con.execute(stmt)
    finally:
        con.close()
    output = {"type": "duckdb", "path": db_path, "schema": "main"}
    return "main", output, None


def _setup_postgres(project_dir):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    import psycopg

    schema = "dmt_rev003_" + uuid.uuid4().hex[:10]
    statements = [
        'CREATE SCHEMA "' + schema + '"',
        'CREATE TABLE "' + schema + '".item (id bigint primary key, '
        "note varchar default '{{x}}' check (note <> '{%'))",
        'COMMENT ON TABLE "' + schema + "\".item IS 'Total {{ 7 * 7 }}'",
        'COMMENT ON COLUMN "' + schema + "\".item.id IS 'a {# b #}'",
    ]
    with psycopg.connect(dsn, autocommit=True) as con:
        for stmt in statements:
            con.execute(stmt)

    def cleanup():
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')

    output = {"type": "postgres", "dsn": dsn, "schema": schema}
    return schema, output, cleanup


def _iter_nodes(manifest):
    nodes = manifest.get("nodes", {})
    if isinstance(nodes, dict):
        return list(nodes.values())
    return list(nodes)


def _find_item_entity(manifest):
    for node in _iter_nodes(manifest):
        uid = str(node.get("unique_id", ""))
        rtype = node.get("resource_type")
        name = str(node.get("name", ""))
        is_entity = rtype == "entity" or uid.startswith("entity.")
        if is_entity and name.lower() == "item":
            return node
    return None


def _find_column(node, name):
    columns = node.get("columns", [])
    if isinstance(columns, dict):
        if name in columns:
            return columns[name]
        for key, col in columns.items():
            if str(key).lower() == name:
                return col
        columns = list(columns.values())
    for col in columns:
        if str(field(col, "name")).lower() == name:
            return col
    return None


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_rev_003_template_like_text_round_trips(adapter, tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    if adapter == "duckdb":
        schema, output, cleanup = _setup_duckdb(project_dir)
    else:
        schema, output, cleanup = _setup_postgres(project_dir)

    try:
        _write_project(project_dir, output)

        code, text = _run(
            interop_task.main,
            ["import", "warehouse", "--schema", schema, "--out", "models/imported"],
            project_dir,
            capsys,
        )
        assert code == 0, "import exited " + repr(code) + ":\n" + text

        code, text = _run(
            _verb_main("plan"),
            ["plan", "--detailed-exitcode"],
            project_dir,
            capsys,
        )
        assert code == 0, "plan exited " + repr(code) + ":\n" + text

        code, text = _run(
            _verb_main("compile"), ["compile"], project_dir, capsys
        )
        assert code == 0, "compile exited " + repr(code) + ":\n" + text

        manifest_path = project_dir / "target" / "manifest.json"
        assert manifest_path.is_file(), "no compiled manifest at " + str(manifest_path)
        manifest = json.loads(manifest_path.read_text())

        node = _find_item_entity(manifest)
        assert node is not None, "compiled manifest has no entity item"
        assert node.get("description") == TABLE_COMMENT, repr(node.get("description"))

        id_col = _find_column(node, "id")
        assert id_col is not None, "entity item has no column id"
        assert field(id_col, "description") == COLUMN_COMMENT, repr(
            field(id_col, "description")
        )
    finally:
        if cleanup is not None:
            cleanup()