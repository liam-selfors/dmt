# hotdocs-criterion: sha256:ffa1117b4ee66128888e908be98c31ced57fe9d4d0b413d31058a5bb6b2448a9
"""CS-REV-001: importing a duckdb warehouse yields model files that compile,
and a subsequent plan against the same database contains no steps."""

import importlib.util
import json
import sys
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


def _load_component(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project_dir / "models").mkdir()
    return db_path


def _create_database(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "CREATE TABLE main.customer ("
            "id INTEGER PRIMARY KEY, "
            "name VARCHAR NOT NULL)"
        )
        con.execute(
            "CREATE TABLE main.orders ("
            "id INTEGER PRIMARY KEY, "
            "customer_id INTEGER REFERENCES main.customer(id), "
            "amount DECIMAL(12,2))"
        )
    finally:
        con.close()


def _common(project_dir):
    return ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]


def _steps_of(plan):
    if isinstance(plan, list):
        return plan
    return field(plan, "steps")


def test_cs_rev_001_imported_warehouse_compiles_and_plans_no_steps(
    tmp_path, monkeypatch, capsys
):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = _write_project(project_dir)
    _create_database(db_path)

    # Relative --out resolves identically whether against cwd or project dir.
    monkeypatch.chdir(project_dir)

    rc_import = interop_task.main(
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"]
        + _common(project_dir)
    )
    out = capsys.readouterr()
    assert rc_import == 0, out.out + out.err

    imported = project_dir / "models" / "imported"
    written = sorted(p for p in imported.rglob("*.yml") if p.is_file())
    assert written, "import wrote no model files under models/imported"
    all_text = "\n".join(p.read_text() for p in written)
    assert "customer" in all_text
    assert "orders" in all_text

    compile_task = _load_component("compile-task")
    rc_compile = compile_task.main(["compile"] + _common(project_dir))
    out = capsys.readouterr()
    assert rc_compile == 0, out.out + out.err
    assert (project_dir / "target" / "manifest.json").is_file()

    deploy_task = _load_component("deploy-task")
    rc_plan = deploy_task.main(["plan"] + _common(project_dir))
    out = capsys.readouterr()
    assert rc_plan == 0, out.out + out.err

    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), "plan did not write target/plan.json"
    plan = json.loads(plan_path.read_text())
    steps = _steps_of(plan)
    assert list(steps) == [], "expected no plan steps, got: " + repr(steps)