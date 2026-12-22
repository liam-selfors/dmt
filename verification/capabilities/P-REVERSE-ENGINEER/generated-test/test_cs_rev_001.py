# hotdocs-criterion: sha256:cd1b0daf26a87b6687ba2e776499620c8ad49963fd049645dfc242bea6b5da66
"""CS-REV-001: importing a live duckdb warehouse yields model files that
compile, and a following plan against the same database has no steps."""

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


def _load_component(slug):
    path, module_name = _component_file(slug)
    if path is None:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _plan_owner():
    candidates = ["plan-task", "migration-task", "deploy-task", "apply-task"]
    gen = _gen_dir()
    for entry in sorted(gen.iterdir()):
        if entry.is_dir() and "plan" in entry.name and entry.name.endswith("-task"):
            if entry.name not in candidates:
                candidates.insert(0, entry.name)
    for slug in candidates:
        path, _ = _component_file(slug)
        if path is not None:
            return _load_component(slug)
    for slug in ["cli", "dmt-cli"]:
        path, _ = _component_file(slug)
        if path is not None:
            return _load_component(slug)
    return None


def _write_project(project):
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str((project / "dev.duckdb").resolve())
    (project / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n",
        encoding="utf-8",
    )
    return db_path


def _create_database(db_path):
    import duckdb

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


def _run(main, verb_args, project, capsys):
    argv = list(verb_args) + [
        "--project-dir", str(project),
        "--profiles-dir", str(project),
    ]
    rc = main(argv)
    out = capsys.readouterr()
    return rc, out.out + out.err


def _plan_steps(plan):
    if isinstance(plan, list):
        return plan
    if isinstance(plan, dict):
        for key in ("steps", "plan", "statements"):
            if key in plan:
                return plan[key]
    return getattr(plan, "steps")


def test_cs_rev_001_warehouse_import_round_trips_to_empty_plan(tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    db_path = _write_project(project)
    _create_database(db_path)

    # dmt import warehouse --schema main --out models/imported
    rc, output = _run(
        interop_task.main,
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"],
        project,
        capsys,
    )
    assert rc == 0, output

    out_dir = project / "models" / "imported"
    written = sorted(p for p in out_dir.rglob("*.yml") if p.is_file())
    assert written, "import wrote no model files under models/imported"
    all_text = "\n".join(p.read_text(encoding="utf-8") for p in written)
    assert "customer" in all_text
    assert "orders" in all_text

    # The written model files compile.
    compile_task = _load_component("compile-task")
    assert compile_task is not None, "compile-task component not found under gen/"
    rc, output = _run(compile_task.main, ["compile"], project, capsys)
    assert rc == 0, output
    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no target/manifest.json"
    manifest_text = manifest_path.read_text(encoding="utf-8")
    assert "entity.shop.customer" in manifest_text
    assert "entity.shop.orders" in manifest_text

    # dmt plan against the same database contains no steps.
    plan_owner = _plan_owner()
    assert plan_owner is not None, "no component owning the plan verb found under gen/"
    rc, output = _run(plan_owner.main, ["plan"], project, capsys)
    assert rc == 0, output

    plan_path = project / "target" / "plan.json"
    assert plan_path.is_file(), "plan wrote no target/plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    steps = _plan_steps(plan)
    assert list(steps) == [], "plan has steps: " + json.dumps(steps, default=str)
    if isinstance(plan, dict) and "changes" in plan:
        assert list(plan["changes"]) == [], json.dumps(plan["changes"], default=str)