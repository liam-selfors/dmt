# hotdocs-criterion: sha256:222d4d2e5c85b25aef4f5bd1f3bb27dbe1b619b04a83c377425b617658153b56
"""CS-REV-001: importing a live duckdb warehouse yields model files that
compile, and a subsequent plan against the same database has no steps."""

import importlib.util
import json
import os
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


def _component_path(slug):
    base = _gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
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


def _plan_main():
    for slug in ("deploy-task", "migration-planner", "compile-task"):
        module = _load_component(slug)
        if module is not None and callable(getattr(module, "main", None)):
            return module.main
    pytest.fail("no component exposing main for the plan verb was found")


def _compile_main():
    module = _load_component("compile-task")
    if module is None or not callable(getattr(module, "main", None)):
        pytest.fail("compile-task main not found")
    return module.main


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles)
    return db_path


def _create_database(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=False)
    try:
        con.execute(
            "CREATE TABLE main.customer ("
            "id BIGINT PRIMARY KEY, "
            "name VARCHAR NOT NULL)"
        )
        con.execute(
            "CREATE TABLE main.orders ("
            "id BIGINT PRIMARY KEY, "
            "customer_id BIGINT NOT NULL REFERENCES main.customer(id), "
            "amount DECIMAL(12,2))"
        )
    finally:
        con.close()


def _common(project_dir):
    return ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]


def _plan_steps(plan):
    if isinstance(plan, list):
        return plan
    if isinstance(plan, dict):
        if "steps" in plan:
            return plan["steps"]
        if "plan" in plan:
            return _plan_steps(plan["plan"])
    pytest.fail("plan.json has no recognizable steps list: " + repr(plan)[:500])


def test_cs_rev_001_import_then_plan_is_empty(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = _write_project(project_dir)
    _create_database(db_path)

    # dmt import warehouse --schema main --out models/imported
    rc = interop_task.main(
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"]
        + _common(project_dir)
    )
    out = capsys.readouterr()
    assert rc == 0, "import failed: " + out.out + out.err

    out_dir = project_dir / "models" / "imported"
    written = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert written, "import wrote no model files under models/imported"
    all_text = "\n".join(p.read_text() for p in written)
    assert "customer" in all_text
    assert "orders" in all_text

    # The imported model files compile.
    rc = _compile_main()(["compile"] + _common(project_dir))
    out = capsys.readouterr()
    assert rc == 0, "compile of imported model files failed: " + out.out + out.err
    manifest_path = project_dir / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no target/manifest.json"
    manifest_text = manifest_path.read_text()
    json.loads(manifest_text)
    assert "entity.shop.customer" in manifest_text
    assert "entity.shop.orders" in manifest_text

    # dmt plan against the same database contains no steps.
    rc = _plan_main()(["plan"] + _common(project_dir))
    out = capsys.readouterr()
    assert rc == 0, "plan failed: " + out.out + out.err
    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), "plan wrote no target/plan.json"
    plan = json.loads(plan_path.read_text())
    steps = _plan_steps(plan)
    assert len(steps) == 0, (
        "plan after import should contain no steps, got: " + repr(steps)[:2000]
    )