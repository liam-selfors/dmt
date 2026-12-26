# hotdocs-criterion: sha256:d8e72492c75594de569dbe626600d41568c715ae55a725c931af21f1e4329373
"""CS-REV-001: importing a duckdb warehouse yields model files that compile
and a plan against the same database with no steps."""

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
    existing = sys.modules.get("dmt_cli")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_cli")


def _write_project(project):
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str((project / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    (project / "models").mkdir()
    return db_path


def _create_database(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "CREATE TABLE customer (id BIGINT PRIMARY KEY, name VARCHAR NOT NULL)"
        )
        con.execute(
            "CREATE TABLE orders ("
            "id BIGINT PRIMARY KEY, "
            "customer_id BIGINT REFERENCES customer(id), "
            "amount DECIMAL(12,2))"
        )
    finally:
        con.close()


def _run(dmt_cli, project, argv, capsys):
    full = list(argv) + [
        "--project-dir", str(project),
        "--profiles-dir", str(project),
    ]
    code = dmt_cli.main(full)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _steps_of(plan):
    if isinstance(plan, list):
        return plan
    if isinstance(plan, dict):
        for key in ("steps", "changes"):
            if key in plan:
                return plan[key]
        return None
    return None


def test_cs_rev_001_import_then_plan_has_no_steps(tmp_path, monkeypatch, capsys):
    project = tmp_path / "project"
    project.mkdir()
    db_path = _write_project(project)
    _create_database(db_path)
    monkeypatch.chdir(project)

    dmt_cli = _load_dmt_cli()

    code, output = _run(
        dmt_cli,
        project,
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"],
        capsys,
    )
    assert code == 0, "import failed (" + repr(code) + "):\n" + output

    out_dir = project / "models" / "imported"
    assert out_dir.is_dir(), "import wrote no output directory:\n" + output
    written = sorted(out_dir.rglob("*.yml")) + sorted(out_dir.rglob("*.yaml"))
    assert written, "import wrote no model files:\n" + output
    stems = {p.stem.lower() for p in written}
    assert "customer" in stems, "no customer model file in " + repr(written)
    assert "orders" in stems, "no orders model file in " + repr(written)

    # The imported model files compile.
    code, output = _run(dmt_cli, project, ["compile"], capsys)
    assert code == 0, "compile of imported models failed (" + repr(code) + "):\n" + output
    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no manifest:\n" + output
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    nodes = field(manifest, "nodes")
    names = set()
    for uid, node in (nodes.items() if isinstance(nodes, dict) else []):
        if str(uid).startswith("entity."):
            names.add(str(uid).split(".")[-1].lower())
    assert "customer" in names and "orders" in names, (
        "compiled manifest lacks customer/orders entities: " + repr(sorted(names))
    )

    # The plan against the same database contains no steps.
    code, output = _run(dmt_cli, project, ["plan"], capsys)
    assert code == 0, "plan failed (" + repr(code) + "):\n" + output
    plan_path = project / "target" / "plan.json"
    assert plan_path.is_file(), "plan wrote no plan.json:\n" + output
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    steps = _steps_of(plan)
    assert steps is not None, "plan.json has no steps list: " + repr(plan)
    assert len(steps) == 0, (
        "plan of imported models has steps:\n"
        + json.dumps(steps, indent=2, default=str)
        + "\n" + output
    )