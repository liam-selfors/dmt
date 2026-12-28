# hotdocs-criterion: sha256:c9426a7e727e1a708fa16711e6c26a8440b24744c9f400ec04a77e9e73f597cb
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


def _component_file(slug):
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
        path, module_name = _component_file(slug)
        if path is not None:
            existing = sys.modules.get(module_name)
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if Path(existing.__file__).resolve() == path.resolve():
                        return existing.main
                except OSError:
                    pass
            return load_module(str(path), module_name).main
    pytest.fail("no component owning the plan verb was found under gen/")


def _write_project(project_dir, dsn, schema):
    (project_dir / "dmt_project.yml").write_text(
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
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")


def _common(project_dir):
    return ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]


def _find_unmanaged(obj):
    if isinstance(obj, dict):
        if "unmanaged" in obj and isinstance(obj["unmanaged"], list):
            return obj["unmanaged"]
        for v in obj.values():
            found = _find_unmanaged(v)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_unmanaged(v)
            if found is not None:
                return found
    return None


def _last_segment(key):
    text = str(key).strip()
    last = text.rsplit(".", 1)[-1]
    return last.strip('"').strip("`").strip("[]")


def test_cs_rev_007_case_colliding_tables_are_not_imported(tmp_path, capsys):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_rev007_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir, dsn, schema)

    conn = psycopg.connect(dsn, autocommit=True)
    try:
        conn.execute('create schema "' + schema + '"')
        conn.execute(
            'create table "' + schema + '"."Orders" (id bigint primary key)'
        )
        conn.execute('create table "' + schema + '".orders (id bigint primary key)')
        conn.execute(
            'create table "' + schema + '".customer (id bigint primary key)'
        )

        # --- dmt import warehouse ---
        capsys.readouterr()
        code = interop_task.main(
            ["import", "warehouse", "--schema", schema, "--out", "models"]
            + _common(project_dir)
        )
        out = capsys.readouterr()
        assert code == 0, out.out + out.err

        models_dir = project_dir / "models"
        written = sorted(p.name for p in models_dir.rglob("*.yml"))
        assert written == ["customer.yml"], written

        warning_lines = [
            line
            for line in out.err.splitlines()
            if "differ only in case" in line and "neither was imported" in line
        ]
        matching = [
            line for line in warning_lines if "Orders" in line and "orders" in line
        ]
        if not matching:
            # allow a warning spread over several lines
            err = out.err
            assert "differ only in case" in err, err
            assert "neither was imported" in err, err
            assert "Orders" in err and "orders" in err, err
            assert "warning" in err.lower(), err
        else:
            assert "warning" in " ".join(matching).lower() or "warning" in out.err.lower()

        # --- dmt plan --detailed-exitcode ---
        plan_main = _plan_main()
        capsys.readouterr()
        code = plan_main(["plan", "--detailed-exitcode"] + _common(project_dir))
        out = capsys.readouterr()
        assert code == 0, out.out + out.err

        plan_path = project_dir / "target" / "plan.json"
        assert plan_path.is_file(), "plan.json not written under target path"
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        unmanaged = _find_unmanaged(plan)
        assert unmanaged is not None, plan
        last = [_last_segment(k) for k in unmanaged]
        assert "Orders" in last, unmanaged
        assert "orders" in last, unmanaged

        # --- add entity orders, dmt plan ---
        (models_dir / "orders.yml").write_text(
            "version: 1\n"
            "entities:\n"
            "  - name: orders\n"
            "    columns:\n"
            "      - name: id\n"
            "        type: bigint\n"
            "        primary_key: true\n",
            encoding="utf-8",
        )
        capsys.readouterr()
        code = plan_main(["plan"] + _common(project_dir))
        out = capsys.readouterr()
        text = out.out + out.err
        assert code == 1, text
        assert "Orders" in text, text
        assert "orders" in text, text
        assert "differ only in case" in text, text
    finally:
        try:
            conn.execute('drop schema if exists "' + schema + '" cascade')
        finally:
            conn.close()