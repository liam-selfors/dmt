# hotdocs-criterion: sha256:ce6e32ab7d93783d53bcd6f72adb75fe4fae72b31fd9b928fd0ee625edea373f
"""CS-REV-006: a hand-made mixed-case postgres table, imported and then
extended with a column and a new referencing entity, applies, converges,
plans clean and tests clean (liam-selfors/dmt#81)."""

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


CONVERGED = "Converged: a fresh plan has no changes."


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


def _component_path(slug):
    base = _gen_dir() / slug
    flat = base / (slug.replace("-", "_") + ".py")
    if flat.is_file():
        return flat
    pkg = base / slug.replace("-", "_") / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _load_component(slug):
    path = _component_path(slug)
    if path is None:
        return None
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


_VERB_FALLBACKS = {
    "plan": ["deploy-task", "plan-task"],
    "apply": ["deploy-task", "apply-task"],
    "test": ["test-task"],
    "compile": ["compile-task"],
}


def _main_for(verb):
    if verb in ("import", "dbt"):
        return interop_task.main
    cli = _load_component("dmt-cli")
    if cli is not None and hasattr(cli, "main"):
        return cli.main
    for slug in _VERB_FALLBACKS.get(verb, []):
        mod = _load_component(slug)
        if mod is not None and hasattr(mod, "main"):
            return mod.main
    raise AssertionError("no component found that owns the verb " + repr(verb))


def run_dmt(capsys, project, verb, *args):
    main = _main_for(verb)
    capsys.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project), "--profiles-dir", str(project),
    ]
    rc = main(argv)
    captured = capsys.readouterr()
    return rc, captured.out + captured.err


def _entity_name(text):
    for line in text.splitlines():
        m = re.match(r"^\s*(?:-\s+)?name:\s*(.+?)\s*$", line)
        if m:
            value = m.group(1)
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            return value
    return None


def _add_column(text, col_name, col_type):
    lines = text.splitlines()
    for i, line in enumerate(lines):
        stripped = line.lstrip()
        indent = len(line) - len(stripped)
        m = re.match(r"^(-\s+)?columns:\s*(.*)$", stripped)
        if not m:
            continue
        rest = m.group(2).strip()
        if rest.startswith("["):
            assert rest.endswith("]"), "unsupported columns layout: " + repr(line)
            head = line[: len(line) - len(line.rstrip())] if False else line.rstrip()
            new_line = head[:-1].rstrip() + ", {name: " + col_name + ", type: " + col_type + "}]"
            lines[i] = new_line
            return "\n".join(lines) + "\n"
        assert rest == "", "unsupported columns layout: " + repr(line)
        j = i + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        assert j < len(lines), "columns list is empty"
        first = lines[j]
        item_indent = len(first) - len(first.lstrip())
        assert first.lstrip().startswith("- "), "unsupported columns layout: " + repr(first)
        last_nonblank = j
        k = j + 1
        while k < len(lines):
            cur = lines[k]
            if not cur.strip():
                k += 1
                continue
            cur_indent = len(cur) - len(cur.lstrip())
            if cur_indent > item_indent or (
                cur_indent == item_indent and cur.lstrip().startswith("- ")
            ):
                last_nonblank = k
                k += 1
                continue
            break
        new_item = [
            " " * item_indent + "- name: " + col_name,
            " " * (item_indent + 2) + "type: " + col_type,
        ]
        lines[last_nonblank + 1:last_nonblank + 1] = new_item
        return "\n".join(lines) + "\n"
    raise AssertionError("no columns list found in imported model file")


def test_cs_rev_006_mixed_case_import_extends_and_converges(tmp_path, capsys, monkeypatch):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_rev_006_" + uuid.uuid4().hex[:12]
    admin = psycopg.connect(dsn, autocommit=True)
    try:
        admin.execute("CREATE SCHEMA " + schema)
        admin.execute(
            "CREATE TABLE " + schema
            + '."Customer" (id bigint primary key, "Email" text)'
        )

        project = tmp_path / "project"
        project.mkdir()
        (project / "models").mkdir()
        (project / "dmt_project.yml").write_text(
            "name: shop\nconfig-version: 1\n", encoding="utf-8"
        )
        (project / "profiles.yml").write_text(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + json.dumps(dsn) + "\n"
            "      schema: " + json.dumps(schema) + "\n",
            encoding="utf-8",
        )
        monkeypatch.chdir(project)

        # Import
        rc, out = run_dmt(
            capsys, project, "import", "warehouse",
            "--schema", schema, "--out", "models",
        )
        assert rc == 0, out

        models = project / "models"
        imported = [p for p in models.rglob("*.yml") if p.is_file()]
        assert imported, "import wrote no model files: " + out
        customer_files = []
        for p in imported:
            text = p.read_text(encoding="utf-8")
            name = _entity_name(text)
            if name is not None and name.lower() == "customer":
                customer_files.append((p, text, name))
        assert len(customer_files) == 1, [str(p) for p in imported]
        customer_path, customer_text, customer_name = customer_files[0]

        # Add column phone (string) to the imported Customer entity
        customer_path.write_text(
            _add_column(customer_text, "phone", "string"), encoding="utf-8"
        )

        # Add entity Order_Line with a native foreign key to Customer's id
        (models / "order_line.yml").write_text(
            "version: 1\n"
            "entities:\n"
            "  - name: Order_Line\n"
            "    columns:\n"
            "      - name: id\n"
            "        type: bigint\n"
            "        primary_key: true\n"
            "      - name: customer_id\n"
            "        type: bigint\n"
            "        references: \"ref(" + repr(customer_name) + ")\"\n",
            encoding="utf-8",
        )

        # Apply
        rc, out = run_dmt(capsys, project, "apply")
        assert rc == 0, out
        assert CONVERGED in out, out

        rows = admin.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s",
            (schema, "Customer"),
        ).fetchall()
        assert {r[0] for r in rows} == {"id", "Email", "phone"}

        rows = admin.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = %s AND table_name = %s",
            (schema, "order_line"),
        ).fetchall()
        assert len(rows) == 1, "table order_line does not exist"

        rc, out = run_dmt(capsys, project, "plan", "--detailed-exitcode")
        assert rc == 0, out

        rc, out = run_dmt(capsys, project, "test")
        assert rc == 0, out
    finally:
        try:
            admin.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            admin.close()