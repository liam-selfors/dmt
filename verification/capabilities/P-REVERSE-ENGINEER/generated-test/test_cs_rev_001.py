# hotdocs-criterion: sha256:ab8eeec5220fb24942e8482ebcf5fc44182818a557537835828b87ac971e8091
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
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _main_for(candidates):
    for slug in candidates:
        module = _load_component(slug)
        if module is not None and callable(getattr(module, "main", None)):
            return module.main
    pytest.fail("no component providing main found among " + repr(candidates))


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir / "dev.duckdb")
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


def _create_warehouse(db_path):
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
            "customer_id BIGINT NOT NULL REFERENCES main.customer (id), "
            "amount DECIMAL(12,2))"
        )
    finally:
        con.close()


def _plan_steps(plan):
    if isinstance(plan, list):
        return plan
    assert isinstance(plan, dict), "plan.json is neither an object nor a list"
    found = False
    collected = []
    for key in ("steps", "changes"):
        if key in plan:
            found = True
            value = plan[key]
            assert isinstance(value, list), key + " in plan.json is not a list"
            collected.extend(value)
    assert found, "plan.json has neither steps nor changes: " + repr(sorted(plan))
    return collected


def test_cs_rev_001_import_then_plan_is_empty(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = _write_project(project_dir)
    _create_warehouse(db_path)

    common = ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]

    # dmt import warehouse --schema main --out models/imported
    rc = interop_task.main(
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"]
        + common
    )
    out = capsys.readouterr()
    assert rc == 0, "import failed: " + out.out + out.err

    out_dir = project_dir / "models" / "imported"
    written = sorted(p for p in out_dir.rglob("*.yml"))
    assert written, "import wrote no model files under models/imported"
    stems = {p.stem.lower() for p in written}
    texts = "\n".join(p.read_text(encoding="utf-8") for p in written)
    assert "customer" in texts and "orders" in texts, texts
    assert {"customer", "orders"} <= stems or (
        "customer" in texts and "orders" in texts
    )

    # The imported model files compile.
    compile_main = _main_for(["compile-task", "dmt-cli"])
    rc = compile_main(["compile"] + common)
    out = capsys.readouterr()
    assert rc == 0, "compile of imported models failed: " + out.out + out.err
    manifest_path = project_dir / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no target/manifest.json"
    manifest_text = manifest_path.read_text(encoding="utf-8")
    assert "entity.shop.customer" in manifest_text
    assert "entity.shop.orders" in manifest_text

    # dmt plan against the same database contains no steps.
    plan_main = _main_for(["plan-task", "dmt-cli"])
    rc = plan_main(["plan"] + common)
    out = capsys.readouterr()
    assert rc == 0, "plan failed: " + out.out + out.err

    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), "plan wrote no target/plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    steps = _plan_steps(plan)
    assert steps == [], "plan is not empty: " + json.dumps(steps, indent=2, default=str)