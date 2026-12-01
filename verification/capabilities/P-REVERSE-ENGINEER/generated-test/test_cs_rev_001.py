# hotdocs-criterion: sha256:ec5a4db164b0834561af17f7a227a958987785db8f5653574e9af9c53deb6839
"""CS-REV-001: a warehouse import compiles back and plans no steps.

Given a duckdb database with tables customer and orders, where orders has a
foreign key to customer, "dmt import warehouse --schema main --out
models/imported" writes model files that compile, and a following
"dmt plan" against the same database contains no steps.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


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


def _component_module(slug):
    """Load a realizing component's module from the tool's gen directory."""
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _run(main, argv):
    try:
        return main(argv)
    except SystemExit as exc:  # argparse usage errors
        code = exc.code
        return code if isinstance(code, int) else 3


def _run_verb(verb, candidates, args, project_dir):
    """Run `dmt <verb> <args>` through the main of the component owning it."""
    argv = [verb] + list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    tried = []
    last = None
    for slug in candidates:
        module = _component_module(slug)
        if module is None or not hasattr(module, "main"):
            continue
        tried.append(slug)
        last = _run(module.main, argv)
        # A usage error (exit 3, or argparse's 2 via SystemExit) from a
        # component that does not own the verb: try the next candidate.
        if last in (2, 3) and slug != candidates[-1]:
            continue
        return last, slug
    assert tried, "no component realizing the verb " + repr(verb) + " was found"
    return last, tried[-1]


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    (project_dir / "models").mkdir()
    return db_path


def _create_warehouse(duckdb, db_path):
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "CREATE TABLE main.customer ("
            " customer_id BIGINT PRIMARY KEY,"
            " name VARCHAR NOT NULL"
            ")"
        )
        con.execute(
            "CREATE TABLE main.orders ("
            " order_id BIGINT PRIMARY KEY,"
            " customer_id BIGINT NOT NULL REFERENCES main.customer (customer_id),"
            " amount DECIMAL(12,2)"
            ")"
        )
    finally:
        con.close()


def _plan_steps(plan):
    if isinstance(plan, list):
        return plan
    assert isinstance(plan, dict), "plan.json is neither an object nor a list"
    assert "steps" in plan, "plan.json has no steps field: " + repr(sorted(plan))
    return plan["steps"]


def test_cs_rev_001_imported_warehouse_compiles_and_plans_no_steps(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = _write_project(project_dir)
    _create_warehouse(duckdb, db_path)

    # dmt import warehouse --schema main --out models/imported
    code = interop_task.main(
        [
            "import",
            "warehouse",
            "--schema",
            "main",
            "--out",
            "models/imported",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    out = capsys.readouterr()
    assert code == 0, "import failed: " + out.out + out.err

    out_dir = project_dir / "models" / "imported"
    written = sorted(p for p in out_dir.rglob("*.yml") if p.is_file())
    assert written, "import wrote no model files under models/imported"
    written_text = "\n".join(p.read_text(encoding="utf-8") for p in written)
    assert "customer" in written_text
    assert "orders" in written_text

    # The imported model files compile.
    code, _ = _run_verb("compile", ["compile-task"], [], project_dir)
    out = capsys.readouterr()
    assert code == 0, "compile of imported models failed: " + out.out + out.err
    manifest_path = project_dir / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no target/manifest.json"
    manifest_text = manifest_path.read_text(encoding="utf-8")
    json.loads(manifest_text)
    assert "entity.shop.customer" in manifest_text
    assert "entity.shop.orders" in manifest_text

    # dmt plan against the same database contains no steps.
    code, _ = _run_verb(
        "plan", ["deploy-task", "plan-task", "compile-task"], [], project_dir
    )
    out = capsys.readouterr()
    assert code == 0, "plan failed: " + out.out + out.err
    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), "plan wrote no target/plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    steps = _plan_steps(plan)
    assert list(steps) == [], "plan has steps: " + repr(steps)