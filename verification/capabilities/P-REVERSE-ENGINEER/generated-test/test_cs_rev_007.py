# hotdocs-criterion: sha256:27b61641ca275f46c2f9ecaae00277bd30cd3f8b96672ac9a7251c6f1dc53824
"""CS-REV-007: tables whose names differ only in case are not imported,
are reported as unmanaged, and an entity colliding with them is refused.

Covers: P-REVERSE-ENGINEER
"""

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


def _gen_dir():
    return next(
        p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen"
    )


def _load_component(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    if flat.is_file():
        return load_module(str(flat), module_name)
    if pkg.is_file():
        return load_module(str(pkg), module_name)
    return None


def _plan_main():
    for slug in ("dmt-cli", "plan-task"):
        mod = _load_component(slug)
        if mod is not None and hasattr(mod, "main"):
            return mod.main
    pytest.fail("no component providing the plan verb was found under gen/")


def _run(main, argv, project_dir, capsys):
    capsys.readouterr()
    full = list(argv) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    try:
        code = main(full)
    except SystemExit as exc:  # pragma: no cover - defensive
        code = exc.code
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _find_key(value, key):
    if isinstance(value, dict):
        if key in value:
            return value[key]
        for v in value.values():
            found = _find_key(v, key)
            if found is not None:
                return found
    elif isinstance(value, list):
        for v in value:
            found = _find_key(v, key)
            if found is not None:
                return found
    return None


def _last_part(name):
    return str(name).split(".")[-1].strip('"')


LOWER_ORDERS = re.compile(r"(?<![A-Za-z0-9_])orders(?![A-Za-z0-9_])")


def test_cs_rev_007_case_colliding_tables(tmp_path, capsys):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_rev007_" + uuid.uuid4().hex[:10]

    admin = psycopg.connect(dsn, autocommit=True)
    try:
        admin.execute('CREATE SCHEMA "' + schema + '"')
        admin.execute(
            'CREATE TABLE "' + schema + '"."Orders" (id bigint primary key)'
        )
        admin.execute('CREATE TABLE "' + schema + '".orders (id bigint primary key)')
        admin.execute(
            'CREATE TABLE "' + schema + '".customer (id bigint primary key)'
        )

        project = tmp_path / "proj"
        project.mkdir()
        (project / "dmt_project.yml").write_text(
            "name: shop\nconfig-version: 1\n", encoding="utf-8"
        )
        profiles = (
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + json.dumps(dsn) + "\n"
            "      schema: " + json.dumps(schema) + "\n"
        )
        (project / "profiles.yml").write_text(profiles, encoding="utf-8")

        # --- import ---
        code, out, err = _run(
            interop_task.main,
            ["import", "warehouse", "--schema", schema, "--out", "models"],
            project,
            capsys,
        )
        assert code == 0, "import failed:\n" + out + "\n" + err
        models = project / "models"
        written = sorted(p for p in models.rglob("*") if p.is_file())
        assert [p.name for p in written] == ["customer.yml"], [
            str(p.relative_to(project)) for p in written
        ]
        assert "Orders" in err, err
        assert LOWER_ORDERS.search(err), err

        # --- plan --detailed-exitcode ---
        plan_main = _plan_main()
        code, out, err = _run(
            plan_main, ["plan", "--detailed-exitcode"], project, capsys
        )
        assert code == 0, "plan failed:\n" + out + "\n" + err
        plan_path = project / "target" / "plan.json"
        assert plan_path.is_file(), "plan.json not written"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        unmanaged = _find_key(plan, "unmanaged")
        assert isinstance(unmanaged, list), plan
        names = [_last_part(u) for u in unmanaged]
        assert "Orders" in names, unmanaged
        assert "orders" in names, unmanaged

        # --- add colliding entity, plan ---
        (models / "orders.yml").write_text(
            "version: 1\n"
            "entities:\n"
            "  - name: orders\n"
            "    columns:\n"
            "      - name: id\n"
            "        type: bigint\n"
            "        primary_key: true\n",
            encoding="utf-8",
        )
        code, out, err = _run(plan_main, ["plan"], project, capsys)
        output = out + "\n" + err
        assert code == 1, "expected exit 1:\n" + output
        assert "Orders" in output, output
        assert LOWER_ORDERS.search(output), output
        low = output.lower()
        assert "case" in low and ("differ" in low or "only" in low), output
    finally:
        try:
            admin.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            admin.close()