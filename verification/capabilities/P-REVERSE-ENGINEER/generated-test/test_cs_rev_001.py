# hotdocs-criterion: sha256:6b3d9374e655155ff58204b06756b4da64a43357fb7f6d969b6beaeb0f4d0e4f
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


def _load_component(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _verb_main(candidates):
    for slug in candidates:
        module = _load_component(slug)
        if module is not None and callable(getattr(module, "main", None)):
            return module.main
    return None


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    return db_path


def _create_database(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path)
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


def test_cs_rev_001_import_warehouse_then_plan_is_empty(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = _write_project(project_dir)
    _create_database(db_path)

    common = ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]

    rc = interop_task.main(
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"]
        + common
    )
    assert rc == 0, "dmt import warehouse failed with exit code " + repr(rc)

    out_dir = project_dir / "models" / "imported"
    written = sorted(p for p in out_dir.rglob("*.yml") if p.is_file())
    assert written, "import wrote no model files under models/imported"
    all_text = "\n".join(p.read_text(encoding="utf-8") for p in written)
    assert "customer" in all_text
    assert "orders" in all_text

    # The imported model files compile.
    compile_main = _verb_main(["compile-task"])
    if compile_main is not None:
        rc = compile_main(["compile"] + common)
        assert rc == 0, "dmt compile of imported models failed with exit code " + repr(rc)
        assert (project_dir / "target" / "manifest.json").is_file()

    # "dmt plan" against the same database contains no steps.
    plan_main = _verb_main(
        ["plan-task", "deploy-task", "migration-planner", "cli", "compile-task"]
    )
    assert plan_main is not None, "no component providing the plan verb was found"
    rc = plan_main(["plan"] + common)
    assert rc == 0, "dmt plan failed with exit code " + repr(rc)

    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), "dmt plan did not write target/plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if isinstance(plan, dict) and "steps" in plan:
        steps = plan["steps"]
    elif isinstance(plan, dict) and "changes" in plan:
        steps = plan["changes"]
    else:
        steps = plan
    assert isinstance(steps, list), "plan.json has no list of steps: " + repr(plan)
    assert steps == [], "plan after import is not empty: " + repr(steps)