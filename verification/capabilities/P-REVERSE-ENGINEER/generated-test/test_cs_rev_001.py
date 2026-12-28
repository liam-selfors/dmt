# hotdocs-criterion: sha256:e3be56a04b2fb6011232456d2b54d0158971e5ac0e7a7bad630a11b8fa47ceb2
"""CS-REV-001: importing a duckdb warehouse writes model files that compile,
and a plan against the same database afterwards contains no steps."""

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
    package = base / "dmt_cli" / "__init__.py"
    if flat.is_file():
        path = flat
    elif package.is_file():
        path = package
    else:
        raise AssertionError("dmt-cli is not available under " + str(base))
    existing = sys.modules.get("dmt_cli")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_cli")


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


def _make_database(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=False)
    try:
        con.execute(
            "CREATE TABLE main.customer ("
            "id BIGINT PRIMARY KEY, "
            "email VARCHAR NOT NULL, "
            "name VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.orders ("
            "id BIGINT PRIMARY KEY, "
            "customer_id BIGINT NOT NULL REFERENCES main.customer(id), "
            "amount DECIMAL(12,2))"
        )
    finally:
        con.close()


def _run(cli, args, project_dir, capsys):
    argv = list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = cli.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def test_cs_rev_001_warehouse_import_compiles_and_plans_no_steps(tmp_path, capsys):
    pytest.importorskip("duckdb")
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = _write_project(project_dir)
    _make_database(db_path)

    cli = _load_dmt_cli()

    # dmt import warehouse --schema main --out models/imported
    code, output = _run(
        cli,
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"],
        project_dir,
        capsys,
    )
    assert code == 0, "import failed (" + repr(code) + "):\n" + output

    out_dir = project_dir / "models" / "imported"
    assert out_dir.is_dir(), "import wrote no directory:\n" + output
    written = sorted(p for p in out_dir.rglob("*.yml") if p.is_file())
    assert written, "import wrote no model files:\n" + output
    texts = {str(p.relative_to(out_dir)): p.read_text(encoding="utf-8") for p in written}
    all_text = "\n".join(texts.values())
    assert "customer" in all_text, texts
    assert "orders" in all_text, texts
    assert "ref('customer')" in all_text or 'ref("customer")' in all_text, texts

    # The written model files compile.
    code, output = _run(cli, ["compile"], project_dir, capsys)
    assert code == 0, "compile of imported model failed (" + repr(code) + "):\n" + output
    manifest_path = project_dir / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no manifest:\n" + output
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    nodes = manifest.get("nodes", {})
    node_values = list(nodes.values()) if isinstance(nodes, dict) else list(nodes)
    entity_names = set()
    for node in node_values:
        if isinstance(node, dict) and node.get("resource_type", "entity") == "entity":
            name = node.get("name")
            if isinstance(name, str):
                entity_names.add(name.lower())
    assert {"customer", "orders"} <= entity_names, sorted(entity_names)

    # dmt plan against the same database: no steps.
    plan_json = project_dir / "target" / "plan.json"
    if plan_json.exists():
        plan_json.unlink()
    code, output = _run(cli, ["plan"], project_dir, capsys)
    assert code == 0, "plan failed (" + repr(code) + "):\n" + output
    assert plan_json.is_file(), "plan wrote no plan.json:\n" + output
    plan = json.loads(plan_json.read_text(encoding="utf-8"))
    assert "steps" in plan or "changes" in plan, sorted(plan)
    if "steps" in plan:
        assert plan["steps"] == [], "plan has steps:\n" + json.dumps(plan["steps"], indent=2)
    if "changes" in plan:
        assert plan["changes"] == [], "plan has changes:\n" + json.dumps(plan["changes"], indent=2)

    # The detailed exit code agrees: 0 means nothing to change.
    code, output = _run(cli, ["plan", "--detailed-exitcode"], project_dir, capsys)
    assert code == 0, "plan --detailed-exitcode reported changes (" + repr(code) + "):\n" + output