# hotdocs-criterion: sha256:ee5d868537beae907d3c02bb4928d6e23f6e9c42d6d8044fe2c749de01feb65b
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


def _gen_dir():
    return next(
        p for p in Path(catalog_introspector.__file__).resolve().parents
        if p.name == "gen"
    )


def _load_cli():
    base = _gen_dir() / "dmt-cli"
    flat = base / "dmt_cli.py"
    path = flat if flat.is_file() else base / "dmt_cli" / "__init__.py"
    if not path.is_file():
        pytest.fail("dmt-cli is not generated at " + str(base))
    existing = sys.modules.get("dmt_cli")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_cli")


def _run(cli, capsys, verb_args, project):
    argv = list(verb_args) + [
        "--project-dir", str(project),
        "--profiles-dir", str(project),
    ]
    try:
        code = cli.main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _write_project(project):
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(project / "dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    (project / "models").mkdir()
    return db_path


def _create_database(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "CREATE TABLE main.customer ("
            + "id BIGINT PRIMARY KEY, "
            + "email VARCHAR NOT NULL)"
        )
        con.execute(
            "CREATE TABLE main.orders ("
            + "id BIGINT PRIMARY KEY, "
            + "customer_id BIGINT NOT NULL REFERENCES main.customer (id), "
            + "amount DECIMAL(12,2))"
        )
    finally:
        con.close()


def test_cs_rev_001_import_compiles_and_plan_is_empty(tmp_path, capsys, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    db_path = _write_project(project)
    _create_database(db_path)
    monkeypatch.chdir(project)

    cli = _load_cli()

    # dmt import warehouse --schema main --out models/imported
    code, out = _run(
        cli, capsys,
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"],
        project,
    )
    assert code == 0, "import failed (" + repr(code) + "):\n" + out

    imported = project / "models" / "imported"
    assert imported.is_dir(), "import wrote no directory models/imported:\n" + out
    written = sorted(p.name for p in imported.rglob("*.yml"))
    assert "customer.yml" in written, written
    assert "orders.yml" in written, written

    orders_text = next(imported.rglob("orders.yml")).read_text(encoding="utf-8")
    assert "ref('customer')" in orders_text or 'ref("customer")' in orders_text, orders_text

    # The imported model files compile.
    code, out = _run(cli, capsys, ["compile"], project)
    assert code == 0, "compile of imported model failed (" + repr(code) + "):\n" + out
    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no target/manifest.json"
    manifest_text = manifest_path.read_text(encoding="utf-8")
    assert "entity.shop.customer" in manifest_text
    assert "entity.shop.orders" in manifest_text

    # dmt plan against the same database contains no steps.
    code, out = _run(cli, capsys, ["plan"], project)
    assert code == 0, "plan failed (" + repr(code) + "):\n" + out
    plan_path = project / "target" / "plan.json"
    assert plan_path.is_file(), "plan wrote no target/plan.json:\n" + out
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if isinstance(plan, dict) and "steps" in plan:
        assert plan["steps"] == [], "plan has steps: " + json.dumps(plan["steps"], indent=2)
    if isinstance(plan, dict) and "changes" in plan:
        assert plan["changes"] == [], "plan has changes: " + json.dumps(plan["changes"], indent=2)

    # A detailed-exitcode plan confirms no changes independent of plan.json's shape.
    code, out = _run(cli, capsys, ["plan", "--detailed-exitcode"], project)
    assert code == 0, "plan --detailed-exitcode reported changes (" + repr(code) + "):\n" + out