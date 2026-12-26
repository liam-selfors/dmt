# hotdocs-criterion: sha256:dae9f22e8d8f28f0ab8b4f249e1b1e7869cd5d97e7212c07b12ca076c1935f52
"""CS-REV-007: tables that differ only in case are skipped on import, stay
unmanaged in the plan, and a model entity colliding with them fails the plan.
"""

import importlib.util
import json
import os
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
        p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen"
    )


def _component_path(slug):
    base = _gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg, module_name
    return None, module_name


def _plan_main():
    for slug in ("dmt-cli", "plan-task"):
        path, module_name = _component_path(slug)
        if path is None:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing.main
            except OSError:
                pass
        module = load_module(str(path), module_name)
        if hasattr(module, "main"):
            return module.main
    pytest.skip("no component providing the plan verb was found under gen/")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _find_key(value, key):
    if isinstance(value, dict):
        for k, v in value.items():
            if k == key:
                yield v
            else:
                yield from _find_key(v, key)
    elif isinstance(value, list):
        for item in value:
            yield from _find_key(item, key)


def _table_name(entry):
    if isinstance(entry, dict):
        for k in ("relation_key", "name", "table", "relation"):
            if k in entry:
                entry = entry[k]
                break
    text = str(entry)
    last = text.split(".")[-1]
    return last.strip('"').strip("`").strip("[]")


@pytest.fixture
def pg_schema():
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_rev_007_" + uuid.uuid4().hex[:10]
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        conn.execute("CREATE SCHEMA " + schema)
        conn.execute(
            "CREATE TABLE " + schema + '."Orders" (id bigint primary key)'
        )
        conn.execute("CREATE TABLE " + schema + ".orders (id bigint primary key)")
        conn.execute("CREATE TABLE " + schema + ".customer (id bigint primary key)")
        yield dsn, schema
    finally:
        try:
            conn.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            conn.close()


def test_cs_rev_007_case_colliding_tables(tmp_path, pg_schema, capfd):
    dsn, schema = pg_schema
    project = tmp_path / "project"
    project.mkdir()
    _write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(
        project / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n",
    )
    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    # When: import warehouse
    capfd.readouterr()
    rc = interop_task.main(
        ["import", "warehouse", "--schema", schema, "--out", "models"] + common
    )
    out, err = capfd.readouterr()
    assert rc == 0, "import exited " + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err

    models = project / "models"
    written = sorted(p.name for p in models.rglob("*.yml")) if models.exists() else []
    assert written == ["customer.yml"], "import wrote " + repr(written)

    assert "Orders" in err, err
    assert "orders" in err, err
    assert "differ only in case" in err, err
    assert "neither was imported" in err, err

    # When: plan --detailed-exitcode
    plan_main = _plan_main()
    rc = plan_main(["plan", "--detailed-exitcode"] + common)
    out, err = capfd.readouterr()
    assert rc == 0, "plan exited " + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err

    plan_path = project / "target" / "plan.json"
    assert plan_path.is_file(), "plan.json not written at " + str(plan_path)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    unmanaged = []
    for value in _find_key(plan, "unmanaged"):
        if isinstance(value, list):
            unmanaged.extend(value)
    names = {_table_name(e) for e in unmanaged}
    assert "Orders" in names, "unmanaged: " + repr(unmanaged)
    assert "orders" in names, "unmanaged: " + repr(unmanaged)

    # When: an entity orders is added and plan runs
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
    rc = plan_main(["plan"] + common)
    out, err = capfd.readouterr()
    output = out + err
    assert rc == 1, "plan exited " + repr(rc) + "\noutput:\n" + output
    assert "Orders" in output, output
    assert "orders" in output, output
    assert "differ only in case" in output, output