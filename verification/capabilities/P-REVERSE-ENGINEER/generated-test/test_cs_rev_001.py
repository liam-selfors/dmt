# hotdocs-criterion: sha256:f3cc952985f54b53955354fc1d0bc1246439b131821035260b56035b78d8b42e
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


def _load_dmt_cli():
    gen = next(
        p for p in Path(catalog_introspector.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "dmt-cli"
    flat = base / "dmt_cli.py"
    path = flat if flat.is_file() else base / "dmt_cli" / "__init__.py"
    if not path.is_file():
        pytest.skip("dmt-cli is not generated")
    existing = sys.modules.get("dmt_cli")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_cli")


def _run(cli, verb_args, project_dir, capsys):
    argv = list(verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    try:
        code = cli.main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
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
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles)
    (project_dir / "models").mkdir(exist_ok=True)
    return db_path


def _find_steps(plan):
    if isinstance(plan, dict):
        for key in ("steps", "changes"):
            if key in plan:
                return plan[key]
    if isinstance(plan, list):
        return plan
    return None


def test_cs_rev_001_import_warehouse_then_plan_has_no_steps(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    cli = _load_dmt_cli()

    project_dir = tmp_path / "project"
    db_path = _write_project(project_dir)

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

    code, output = _run(
        cli,
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"],
        project_dir,
        capsys,
    )
    assert code == 0, output

    out_dir = project_dir / "models" / "imported"
    written = sorted(out_dir.rglob("*.yml")) + sorted(out_dir.rglob("*.yaml"))
    assert written, "import wrote no model files: " + output
    all_text = "\n".join(p.read_text() for p in written)
    assert "customer" in all_text
    assert "orders" in all_text

    code, output = _run(cli, ["compile"], project_dir, capsys)
    assert code == 0, output
    manifest_path = project_dir / "target" / "manifest.json"
    assert manifest_path.is_file(), output
    manifest_text = manifest_path.read_text()
    assert "entity.shop.customer" in manifest_text
    assert "entity.shop.orders" in manifest_text

    code, output = _run(cli, ["plan"], project_dir, capsys)
    assert code == 0, output

    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), output
    plan = json.loads(plan_path.read_text())
    steps = _find_steps(plan)
    assert steps is not None, "plan.json has no steps list: " + json.dumps(plan)[:2000]
    assert list(steps) == [], "plan is not empty: " + json.dumps(steps)[:2000]