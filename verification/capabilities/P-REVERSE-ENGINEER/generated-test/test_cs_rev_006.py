# hotdocs-criterion: sha256:0219efbbb34768a3e351b52ea4d8092844567aeb951f6c664aef49d048716044
"""CS-REV-006: a hand-made mixed-case postgres table, imported, extended and
applied with quoting off, converges and stays converged (liam-selfors/dmt#81)."""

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


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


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
        p
        for p in Path(catalog_introspector.__file__).resolve().parents
        if p.name == "gen"
    )


def _load_dmt_cli():
    base = _gen_dir() / "dmt-cli"
    flat = base / "dmt_cli.py"
    path = flat if flat.is_file() else base / "dmt_cli" / "__init__.py"
    if not path.is_file():
        pytest.skip("dmt-cli is not generated")
    existing = sys.modules.get("dmt_cli")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "dmt_cli")


def _common(project_dir):
    return ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]


def _run(main, argv, project_dir, capfd):
    capfd.readouterr()
    code = main(list(argv) + _common(project_dir))
    captured = capfd.readouterr()
    return code, captured.out, captured.err


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _add_phone_column(text):
    lines = text.splitlines(keepends=True)
    candidates = [
        (_indent(line), i)
        for i, line in enumerate(lines)
        if line.strip() == "columns:"
    ]
    assert candidates, "imported Customer file has no block-style columns list:\n" + text
    _key_indent, ci = min(candidates)
    dash_indent = None
    end = len(lines)
    for j in range(ci + 1, len(lines)):
        line = lines[j]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        ind = _indent(line)
        if dash_indent is None:
            assert stripped.startswith("-"), "unexpected columns layout:\n" + text
            dash_indent = ind
            continue
        if ind < dash_indent or (ind == dash_indent and not stripped.startswith("-")):
            end = j
            break
    assert dash_indent is not None, "columns list is empty:\n" + text
    while end - 1 > ci and not lines[end - 1].strip():
        end -= 1
    if end > 0 and not lines[end - 1].endswith("\n"):
        lines[end - 1] = lines[end - 1] + "\n"
    pad = " " * dash_indent
    lines[end:end] = [pad + "- name: phone\n", pad + "  type: string\n"]
    return "".join(lines)


@pytest.fixture
def pg_schema():
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_rev_006_" + uuid.uuid4().hex[:10]
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        conn.execute('create schema "' + schema + '"')
        conn.execute(
            'create table "' + schema + '"."Customer" '
            '(id bigint primary key, "Email" text)'
        )
        yield dsn, schema, conn
    finally:
        try:
            conn.execute('drop schema if exists "' + schema + '" cascade')
        finally:
            conn.close()


def _columns_of(conn, schema, table):
    rows = conn.execute(
        "select column_name from information_schema.columns "
        "where table_schema = %s and table_name = %s",
        (schema, table),
    ).fetchall()
    return {r[0] for r in rows}


def _table_exists(conn, schema, table):
    rows = conn.execute(
        "select 1 from information_schema.tables "
        "where table_schema = %s and table_name = %s",
        (schema, table),
    ).fetchall()
    return len(rows) > 0


def test_cs_rev_006_import_extend_apply_converges_with_quoting_off(
    pg_schema, tmp_path, capfd
):
    dsn, schema, conn = pg_schema
    project = tmp_path / "project"
    project.mkdir()

    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
    )

    dmt_cli = _load_dmt_cli()

    # dmt import warehouse
    code, out, err = _run(
        interop_task.main,
        ["import", "warehouse", "--schema", schema, "--out", "models"],
        project,
        capfd,
    )
    assert code == 0, "import failed:\n" + out + "\n" + err

    models = project / "models"
    customer_files = [
        p for p in models.rglob("*.yml") if p.stem.lower() == "customer"
    ]
    assert len(customer_files) == 1, (
        "expected one imported Customer file, got "
        + repr(sorted(str(p) for p in models.rglob("*")))
    )
    customer_file = customer_files[0]
    original = customer_file.read_text()
    assert "Customer" in original, original

    # add the column phone (string) to the imported Customer entity
    customer_file.write_text(_add_phone_column(original))

    # add the entity Order_Line with a native foreign key to Customer's id
    (models / "Order_Line.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: Order_Line\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: " + json.dumps("ref('Customer')") + "\n"
    )

    # dmt apply
    code, out, err = _run(dmt_cli.main, ["apply"], project, capfd)
    combined = out + "\n" + err
    assert code == 0, "apply failed:\n" + combined
    assert "Converged: a fresh plan has no changes." in combined, combined

    # database state
    assert _columns_of(conn, schema, "Customer") == {"id", "Email", "phone"}
    assert _table_exists(conn, schema, "order_line"), (
        "table order_line missing in schema " + schema
    )

    # dmt plan --detailed-exitcode
    code, out, err = _run(
        dmt_cli.main, ["plan", "--detailed-exitcode"], project, capfd
    )
    assert code == 0, "plan not converged:\n" + out + "\n" + err

    # dmt test
    code, out, err = _run(dmt_cli.main, ["test"], project, capfd)
    assert code == 0, "test failed:\n" + out + "\n" + err