# hotdocs-criterion: sha256:5ca87768e90bdef9bfb1119ce18824af74adffe34284a84d0df04250ce96d81f
"""CS-REV-006: an imported mixed-case postgres table stays the same table
after the model is extended and applied with quoting off (liam-selfors/dmt#81)."""

import importlib.util
import json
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


def _load_dmt_cli():
    base = _gen_dir() / "dmt-cli"
    flat = base / "dmt_cli.py"
    path = flat if flat.is_file() else base / "dmt_cli" / "__init__.py"
    if not path.is_file():
        pytest.skip("dmt-cli is not generated")
    if "dmt_cli" in sys.modules:
        existing = sys.modules["dmt_cli"]
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_cli")


def _common(project):
    return ["--project-dir", str(project), "--profiles-dir", str(project)]


def _run(capsys, fn, argv):
    capsys.readouterr()
    code = fn(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _write_project(project, dsn, schema):
    (project / "models").mkdir(parents=True, exist_ok=True)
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


def _find_customer_file(models_dir):
    candidates = sorted(p for p in models_dir.rglob("*.yml") if p.is_file())
    for p in candidates:
        if p.stem.lower() == "customer":
            return p
    for p in candidates:
        if re.search(r"name:\s*['\"]?Customer['\"]?\s*$", p.read_text(), re.M):
            return p
    return None


def _entity_name(text):
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if re.match(r"^\s*entities:\s*$", line):
            for later in lines[i + 1:]:
                m = re.match(r"^\s*-?\s*name:\s*(.+?)\s*$", later)
                if m:
                    return m.group(1).strip().strip("'\"")
    m = re.search(r"^\s*-?\s*name:\s*(.+?)\s*$", text, re.M)
    return m.group(1).strip().strip("'\"") if m else "Customer"


def _add_phone_column(text):
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if re.match(r"^\s*-?\s*columns:\s*$", line):
            for j in range(i + 1, len(lines)):
                if lines[j].strip() == "":
                    continue
                m = re.match(r"^(\s*)-\s", lines[j])
                assert m, "unexpected columns layout in imported file:\n" + text
                indent = m.group(1)
                new = (
                    indent + "- name: phone\n"
                    + indent + "  type: string\n"
                )
                lines.insert(j, new)
                return "".join(lines)
    raise AssertionError("no block-style columns list in imported file:\n" + text)


def test_cs_rev_006_imported_mixed_case_table_extends_and_converges(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    try:
        import psycopg
    except ImportError:
        pytest.skip("psycopg is not installed")

    dmt_cli = _load_dmt_cli()
    schema = "dmt_rev006_" + uuid.uuid4().hex[:10]
    project = tmp_path / "project"
    project.mkdir()
    _write_project(project, dsn, schema)

    admin = psycopg.connect(dsn, autocommit=True)
    try:
        admin.execute('CREATE SCHEMA "' + schema + '"')
        admin.execute(
            'CREATE TABLE "' + schema + '"."Customer" '
            '(id bigint PRIMARY KEY, "Email" text)'
        )

        # Import.
        code, out = _run(
            capsys,
            interop_task.main,
            ["import", "warehouse", "--schema", schema, "--out", "models"]
            + _common(project),
        )
        assert code == 0, out

        customer_file = _find_customer_file(project / "models")
        assert customer_file is not None, "no imported Customer model file"
        original = customer_file.read_text()
        entity = _entity_name(original)

        # Add phone (string) to the imported Customer entity.
        customer_file.write_text(_add_phone_column(original))

        # Add Order_Line with a native foreign key to Customer's id.
        (project / "models" / "order_line.yml").write_text(
            "version: 1\n"
            "entities:\n"
            "  - name: Order_Line\n"
            "    columns:\n"
            "      - name: id\n"
            "        type: bigint\n"
            "        primary_key: true\n"
            "      - name: customer_id\n"
            "        type: bigint\n"
            "        references: " + json.dumps("ref('" + entity + "')") + "\n"
        )

        # Apply.
        code, out = _run(capsys, dmt_cli.main, ["apply"] + _common(project))
        assert code == 0, out
        assert "Converged: a fresh plan has no changes." in out, out

        rows = admin.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s",
            (schema, "Customer"),
        ).fetchall()
        columns = {r[0] for r in rows}
        assert {"id", "Email", "phone"} <= columns, columns

        exists = admin.execute(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema = %s AND table_name = %s",
            (schema, "order_line"),
        ).fetchall()
        assert exists, "table order_line was not created"

        code, out = _run(
            capsys, dmt_cli.main, ["plan", "--detailed-exitcode"] + _common(project)
        )
        assert code == 0, out

        code, out = _run(capsys, dmt_cli.main, ["test"] + _common(project))
        assert code == 0, out
    finally:
        try:
            admin.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            admin.close()