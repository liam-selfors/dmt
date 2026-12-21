# hotdocs-criterion: sha256:2d3951adfb6a502632500c0a8fc8671b43f1e55403b2a01024b3f450a57088bd
"""CS-REV-001: a duckdb warehouse imported with `dmt import warehouse`
compiles, and `dmt plan` against the same database contains no steps."""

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


def _load_component(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    package = base / module_name / "__init__.py"
    if flat.is_file():
        path = flat
    elif package.is_file():
        path = package
    else:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _verb_owner(verb, slugs):
    for slug in slugs:
        module = _load_component(slug)
        if module is not None and hasattr(module, "main"):
            return module
    pytest.skip("no realizing component found for the '" + verb + "' verb")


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
    (project_dir / "models").mkdir()
    return db_path


def _create_warehouse(db_path):
    import duckdb

    con = duckdb.connect(database=db_path, read_only=False)
    try:
        con.execute(
            "CREATE TABLE main.customer ("
            "id BIGINT PRIMARY KEY, "
            "name VARCHAR NOT NULL, "
            "email VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.orders ("
            "id BIGINT PRIMARY KEY, "
            "customer_id BIGINT NOT NULL REFERENCES main.customer (id), "
            "amount DECIMAL(12,2), "
            "ordered_at DATE)"
        )
    finally:
        con.close()


def _run(module, argv, project_dir, capsys):
    full = list(argv) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = module.main(full)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _plan_steps(plan):
    if isinstance(plan, list):
        return plan
    if isinstance(plan, dict):
        for key in ("steps", "changes", "statements"):
            if key in plan and isinstance(plan[key], list):
                return plan[key]
    raise AssertionError("plan.json has no list of steps: " + repr(plan)[:2000])


def test_cs_rev_001_imported_warehouse_compiles_and_plans_no_steps(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = _write_project(project_dir)
    _create_warehouse(db_path)

    # dmt import warehouse --schema main --out models/imported
    code, output = _run(
        interop_task,
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"],
        project_dir,
        capsys,
    )
    assert code == 0, "import failed (" + repr(code) + "):\n" + output

    out_dir = project_dir / "models" / "imported"
    written = sorted(p for p in out_dir.rglob("*.yml") if p.is_file())
    assert written, "import wrote no model files under " + str(out_dir)
    all_text = "\n".join(p.read_text(encoding="utf-8") for p in written)
    assert "customer" in all_text
    assert "orders" in all_text

    # The written model files compile.
    compile_task = _verb_owner("compile", ["compile-task", "cli", "dmt-cli"])
    argv = ["compile"]
    code, output = _run(compile_task, argv, project_dir, capsys)
    assert code == 0, "compile of imported model files failed (" + repr(code) + "):\n" + output
    manifest_path = project_dir / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no target/manifest.json"
    manifest_text = manifest_path.read_text(encoding="utf-8")
    assert "entity.shop.customer" in manifest_text or '"customer"' in manifest_text
    assert "entity.shop.orders" in manifest_text or '"orders"' in manifest_text

    # dmt plan against the same database contains no steps.
    plan_task = _verb_owner("plan", ["plan-task", "cli", "dmt-cli"])
    code, output = _run(plan_task, ["plan"], project_dir, capsys)
    assert code == 0, "plan failed (" + repr(code) + "):\n" + output
    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), "plan wrote no target/plan.json:\n" + output
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    steps = _plan_steps(plan)
    assert steps == [], "plan after import is not empty: " + repr(steps)[:2000]