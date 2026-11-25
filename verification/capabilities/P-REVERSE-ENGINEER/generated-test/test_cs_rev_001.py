# hotdocs-criterion: sha256:e86bb9d609223d48c933006f9a85c80cc44b25396810add4e74af0c285901d7e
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


def _load_component(slug):
    path, module_name = _component_path(slug)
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


def _load_first(slugs):
    for slug in slugs:
        module = _load_component(slug)
        if module is not None and hasattr(module, "main"):
            return module
    pytest.fail("no component providing main found among " + repr(slugs))


def _write_project(project):
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    (project / "models").mkdir()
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


def _common(project):
    return ["--project-dir", str(project), "--profiles-dir", str(project)]


def _collect_steps(value, found):
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "steps" and isinstance(item, list):
                found.append(item)
            else:
                _collect_steps(item, found)
    elif isinstance(value, list):
        for item in value:
            _collect_steps(item, found)


def test_cs_rev_001_imported_warehouse_compiles_and_plans_no_steps(
    tmp_path, monkeypatch, capsys
):
    project = tmp_path / "project"
    project.mkdir()
    db_path = _write_project(project)
    _create_database(db_path)
    monkeypatch.chdir(project)

    rc = interop_task.main(
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"]
        + _common(project)
    )
    out = capsys.readouterr()
    assert rc == 0, "import failed: " + out.out + out.err

    imported = project / "models" / "imported"
    files = sorted(p for p in imported.rglob("*.yml") if p.is_file())
    assert files, "import wrote no model files"
    text = "\n".join(p.read_text(encoding="utf-8") for p in files)
    assert "customer" in text
    assert "orders" in text
    assert "references" in text

    compile_task = _load_first(["compile-task"])
    rc = compile_task.main(["compile"] + _common(project))
    out = capsys.readouterr()
    assert rc == 0, "compile of imported models failed: " + out.out + out.err

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file()
    manifest_text = manifest_path.read_text(encoding="utf-8")
    assert "entity.shop.customer" in manifest_text
    assert "entity.shop.orders" in manifest_text

    planner = _load_first(["plan-task", "deploy-task", "dmt-cli"])
    rc = planner.main(["plan"] + _common(project))
    out = capsys.readouterr()
    assert rc == 0, "plan failed: " + out.out + out.err

    plan_path = project / "target" / "plan.json"
    assert plan_path.is_file(), "plan did not write target/plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    found = []
    _collect_steps(plan, found)
    assert found, "plan.json has no steps list: " + repr(plan)
    for steps in found:
        assert steps == [], "plan contains steps: " + repr(steps)