# hotdocs-criterion: sha256:71c45c560379ebecc5bf9807dd80bed4a001751accc9789450947bade5878b52
"""CS-REV-007: tables whose names differ only in case are not imported,
are reported as unmanaged by plan, and a model entity colliding with them
makes plan fail with a message naming both and saying they differ only in
case (liam-selfors/dmt#81)."""

import importlib.util
import json
import os
import re
import sys
import uuid
from pathlib import Path

import pytest

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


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
    pkg = base / "dmt_cli" / "__init__.py"
    path = flat if flat.is_file() else pkg
    if not path.is_file():
        pytest.fail("dmt-cli not found under " + str(base))
    existing = sys.modules.get("dmt_cli")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_cli")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(project, dsn, schema):
    _write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
    )
    _write(project / "profiles.yml", profiles)


def _common(project):
    return ["--project-dir", str(project), "--profiles-dir", str(project)]


def _find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            yield obj[key]
        for v in obj.values():
            yield from _find_key(v, key)
    elif isinstance(obj, list):
        for v in obj:
            yield from _find_key(v, key)


def _last_name(entry):
    if isinstance(entry, dict):
        for k in ("relation_key", "name", "relation", "table"):
            if k in entry:
                entry = entry[k]
                break
    text = str(entry)
    last = text.split(".")[-1]
    return last.strip().strip('"').strip("`").strip("[]")


def test_cs_rev_007_case_colliding_tables(tmp_path, capsys):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_rev_007_" + uuid.uuid4().hex[:12]
    project = tmp_path / "project"
    project.mkdir()
    _make_project(project, dsn, schema)

    conn = psycopg.connect(dsn, autocommit=True)
    try:
        conn.execute('CREATE SCHEMA "' + schema + '"')
        conn.execute('CREATE TABLE "' + schema + '"."Orders" (id bigint primary key)')
        conn.execute('CREATE TABLE "' + schema + '".orders (id bigint primary key)')
        conn.execute('CREATE TABLE "' + schema + '".customer (id bigint primary key)')

        # --- import ---
        capsys.readouterr()
        code = interop_task.main(
            ["import", "warehouse", "--schema", schema, "--out", "models"]
            + _common(project)
        )
        out = capsys.readouterr()
        assert code == 0, out.out + out.err

        models = project / "models"
        written = sorted(p for p in models.rglob("*.yml") if p.is_file())
        names = [p.name for p in written]
        assert names == ["customer.yml"], names

        assert '"Orders"' in out.err or "Orders" in out.err, out.err
        assert re.search(r"(?<![A-Za-z_])orders(?![A-Za-z_])", out.err), out.err

        # --- plan --detailed-exitcode ---
        cli = _load_dmt_cli()
        capsys.readouterr()
        code = cli.main(["plan", "--detailed-exitcode"] + _common(project))
        out = capsys.readouterr()
        assert code == 0, out.out + out.err

        plan_path = project / "target" / "plan.json"
        assert plan_path.is_file()
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        unmanaged_lists = list(_find_key(plan, "unmanaged"))
        assert unmanaged_lists, "plan.json has no 'unmanaged' list"
        unmanaged = set()
        for lst in unmanaged_lists:
            if isinstance(lst, list):
                for entry in lst:
                    unmanaged.add(_last_name(entry))
        assert "Orders" in unmanaged, unmanaged
        assert "orders" in unmanaged, unmanaged

        # --- add entity orders, plan ---
        _write(
            models / "orders.yml",
            "version: 1\n"
            "entities:\n"
            "  - name: orders\n"
            "    columns:\n"
            "      - name: id\n"
            "        type: bigint\n"
            "        primary_key: true\n",
        )
        capsys.readouterr()
        code = cli.main(["plan"] + _common(project))
        out = capsys.readouterr()
        text = out.out + out.err
        assert code == 1, text
        assert "Orders" in text, text
        assert re.search(r"(?<![A-Za-z_])orders(?![A-Za-z_])", text), text
        assert "case" in text.lower(), text
    finally:
        try:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            conn.close()