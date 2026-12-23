# hotdocs-criterion: sha256:ca75f026e7d5a07c86c4d826040f41e61942a293bd19185ebee722906a8a1a97
"""CS-REV-001: importing a duckdb warehouse yields model files that compile,
and a plan against the same database contains no steps."""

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
    if "dmt_cli" in sys.modules:
        existing = sys.modules["dmt_cli"]
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_cli")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(project_dir):
    _write(project_dir / "dmt_project.yml", "name: shop\n" + "config-version: 1\n")
    db_path = str(project_dir / "dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    _write(project_dir / "profiles.yml", profiles)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    return db_path


def _seed_database(db_path):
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


def _run(cli, verb_args, project_dir, capsys):
    argv = list(verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = cli.main(argv)
    out = capsys.readouterr()
    return code, out.out + out.err


def _plan_step_lists(plan):
    found = []
    if isinstance(plan, dict):
        for key in ("steps", "changes", "statements"):
            if key in plan and isinstance(plan[key], list):
                found.append((key, plan[key]))
    elif isinstance(plan, list):
        found.append(("<root>", plan))
    return found


def test_cs_rev_001_import_warehouse_compiles_and_plans_no_steps(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = _make_project(project_dir)
    _seed_database(db_path)

    cli = _load_dmt_cli()

    # Import the warehouse.
    code, output = _run(
        cli,
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"],
        project_dir,
        capsys,
    )
    assert code == 0, "dmt import warehouse failed (" + repr(code) + "):\n" + output

    out_dir = project_dir / "models" / "imported"
    assert out_dir.is_dir(), "import wrote no output directory"
    written = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert written, "import wrote no model files"
    all_text = "\n".join(p.read_text(encoding="utf-8") for p in written)
    assert "customer" in all_text
    assert "orders" in all_text
    for p in written:
        first = next(
            (ln for ln in p.read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.lstrip().startswith("#")),
            "",
        )
        assert first.strip().replace(" ", "") == "version:1", (
            "model file " + str(p) + " does not start with version: 1"
        )

    # The written model files compile.
    code, output = _run(cli, ["compile"], project_dir, capsys)
    assert code == 0, "dmt compile failed (" + repr(code) + "):\n" + output
    manifest_path = project_dir / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no target/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    nodes = manifest.get("nodes", {}) if isinstance(manifest, dict) else {}
    node_ids = list(nodes.keys()) if isinstance(nodes, dict) else [
        str(field(n, "unique_id")) for n in nodes
    ]
    assert any(i.endswith(".customer") for i in node_ids), node_ids
    assert any(i.endswith(".orders") for i in node_ids), node_ids

    # The plan against the same database contains no steps.
    code, output = _run(cli, ["plan"], project_dir, capsys)
    assert code == 0, "dmt plan failed (" + repr(code) + "):\n" + output
    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), "plan wrote no target/plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    lists = _plan_step_lists(plan)
    assert lists, "plan.json holds no steps list: " + repr(plan)[:2000]
    for key, items in lists:
        assert items == [], (
            "plan is not empty (" + key + "): " + json.dumps(items, default=str)[:4000]
        )