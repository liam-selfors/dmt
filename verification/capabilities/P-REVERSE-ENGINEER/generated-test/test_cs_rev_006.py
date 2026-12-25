# hotdocs-criterion: sha256:04b66f9145774885937bc1c40bcf878af2439b10c80fb65a0023e24e1521ec3f
import importlib.util
import os
import re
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


DSN_VAR = "DMT_TEST_POSTGRES_DSN"
CONVERGED = "Converged: a fresh plan has no changes."


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(catalog_introspector.__file__).resolve().parents if p.name == "gen"
    )


def _load_component(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    package = base / module_name / "__init__.py"
    if flat.is_file():
        path = flat
    elif package.is_file():
        path = package
    else:
        pytest.fail("component " + slug + " not found under " + str(_gen_dir()))
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _write_project(project, dsn, schema):
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    (project / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + repr(dsn) + "\n"
        + "      schema: " + repr(schema) + "\n"
    )


def _run(main, verb_args, project, capfd):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir", str(project),
        "--profiles-dir", str(project),
    ]
    code = main(argv)
    out = capfd.readouterr()
    return code, out.out + out.err


NAME_LINE = re.compile(r"""^\s*(?:-\s+)?name:\s*["']?Customer["']?\s*$""")


def _find_customer_file(models_dir):
    for path in sorted(models_dir.rglob("*.yml")) + sorted(models_dir.rglob("*.yaml")):
        text = path.read_text()
        for line in text.splitlines():
            if NAME_LINE.match(line):
                return path
    return None


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _append_column(text, name, type_):
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip() == "columns:":
            start = i
            break
    assert start is not None, "imported Customer file has no block 'columns:' key:\n" + text
    item_indent = None
    for j in range(start + 1, len(lines)):
        if lines[j].strip() and not lines[j].strip().startswith("#"):
            item_indent = _indent(lines[j])
            assert lines[j].lstrip().startswith("-"), "unexpected columns layout:\n" + text
            break
    assert item_indent is not None, "empty columns list:\n" + text
    end = len(lines)
    for j in range(start + 1, len(lines)):
        stripped = lines[j].strip()
        if not stripped or stripped.startswith("#"):
            continue
        ind = _indent(lines[j])
        if ind < item_indent or (ind == item_indent and not stripped.startswith("-")):
            end = j
            break
    # do not split trailing blank lines away from the next key; insert after last content
    insert_at = end
    while insert_at > start + 1 and not lines[insert_at - 1].strip():
        insert_at -= 1
    new_lines = [
        " " * item_indent + "- name: " + name,
        " " * (item_indent + 2) + "type: " + type_,
    ]
    lines[insert_at:insert_at] = new_lines
    return "\n".join(lines) + "\n"


def test_cs_rev_006_imported_mixed_case_table_extends_and_converges(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    dmt_cli = _load_component("dmt-cli")

    schema = "dmt_cs_rev_006_" + uuid.uuid4().hex[:10]
    project = tmp_path / "project"
    project.mkdir()
    _write_project(project, dsn, schema)

    admin = psycopg.connect(dsn, autocommit=True)
    try:
        admin.execute('CREATE SCHEMA "' + schema + '"')
        admin.execute(
            'CREATE TABLE "' + schema + '"."Customer" '
            + '(id bigint primary key, "Email" text)'
        )

        # import
        code, output = _run(
            interop_task.main,
            ["import", "warehouse", "--schema", schema, "--out", "models"],
            project,
            capfd,
        )
        assert code == 0, output

        models_dir = project / "models"
        customer_file = _find_customer_file(models_dir)
        assert customer_file is not None, "no imported model file declares Customer"

        # add column phone (string) to the imported Customer entity
        customer_file.write_text(_append_column(customer_file.read_text(), "phone", "string"))

        # add the new entity Order_Line
        (models_dir / "order_line.yml").write_text(
            "version: 1\n"
            + "entities:\n"
            + "  - name: Order_Line\n"
            + "    columns:\n"
            + "      - name: id\n"
            + "        type: bigint\n"
            + "        primary_key: true\n"
            + "      - name: customer_id\n"
            + "        type: bigint\n"
            + "        references: " + '"' + "ref('Customer')" + '"' + "\n"
        )

        # apply
        code, output = _run(dmt_cli.main, ["apply"], project, capfd)
        assert code == 0, output
        assert CONVERGED in output, output

        # table "Customer" has columns id, Email and phone
        rows = admin.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s",
            (schema, "Customer"),
        ).fetchall()
        assert sorted(r[0] for r in rows) == sorted(["id", "Email", "phone"]), rows

        # table order_line exists
        rows = admin.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = %s AND table_name = %s",
            (schema, "order_line"),
        ).fetchall()
        assert len(rows) == 1, rows

        # plan --detailed-exitcode exits 0
        code, output = _run(dmt_cli.main, ["plan", "--detailed-exitcode"], project, capfd)
        assert code == 0, output

        # test exits 0
        code, output = _run(dmt_cli.main, ["test"], project, capfd)
        assert code == 0, output
    finally:
        try:
            admin.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            admin.close()