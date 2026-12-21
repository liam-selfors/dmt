# hotdocs-criterion: sha256:b8ac7fa9902f91ef41f5c2fdf14ef5c7a7432b76ee1ad55d68437d45b64d76db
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
    base = _gen_dir() / slug
    module_name = slug.replace("-", "_")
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


def _owner_of(candidates):
    for slug in candidates:
        module = _load_component(slug)
        if module is not None and hasattr(module, "main"):
            return module
    return None


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir / "dev.duckdb")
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


def _create_database(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=False)
    try:
        con.execute(
            "CREATE TABLE main.customer ("
            "customer_id INTEGER PRIMARY KEY, "
            "name VARCHAR NOT NULL)"
        )
        con.execute(
            "CREATE TABLE main.orders ("
            "order_id INTEGER PRIMARY KEY, "
            "customer_id INTEGER NOT NULL REFERENCES main.customer (customer_id), "
            "amount DECIMAL(12,2))"
        )
    finally:
        con.close()


def _plan_steps(plan_data):
    if isinstance(plan_data, list):
        return plan_data
    assert isinstance(plan_data, dict), plan_data
    for key in ("steps", "changes"):
        if key in plan_data:
            return plan_data[key]
    raise AssertionError("plan.json has neither steps nor changes: " + repr(plan_data))


def test_cs_rev_001_imported_warehouse_compiles_and_plans_no_steps(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = _write_project(project_dir)
    _create_database(db_path)
    d = str(project_dir)

    rc = interop_task.main(
        [
            "import",
            "warehouse",
            "--schema",
            "main",
            "--out",
            "models/imported",
            "--project-dir",
            d,
            "--profiles-dir",
            d,
        ]
    )
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    out_dir = project_dir / "models" / "imported"
    written = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert written, "import wrote no model files under models/imported"
    all_text = "\n".join(p.read_text(encoding="utf-8") for p in written)
    assert "customer" in all_text
    assert "orders" in all_text

    # The written model files compile.
    compile_owner = _owner_of(["compile-task"])
    if compile_owner is not None:
        rc = compile_owner.main(
            ["compile", "--project-dir", d, "--profiles-dir", d]
        )
        out = capsys.readouterr()
        assert rc == 0, out.out + out.err

    plan_owner = _owner_of(["plan-task", "deploy-task"])
    assert plan_owner is not None, "no component owning the plan verb was found"

    rc = plan_owner.main(["plan", "--project-dir", d, "--profiles-dir", d])
    out = capsys.readouterr()
    # A successful plan also proves the imported model files compiled.
    assert rc == 0, out.out + out.err

    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), "dmt plan wrote no target/plan.json"
    plan_data = json.loads(plan_path.read_text(encoding="utf-8"))
    steps = _plan_steps(plan_data)
    assert isinstance(steps, list), steps
    assert steps == [], "plan is not empty: " + json.dumps(steps, indent=2, default=str)