# hotdocs-criterion: sha256:53e0c0dba1964094cfdd9945b84a24dbd3459c62d4b2380acadb6c341d883db2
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


def _load_dmt_cli():
    base = _gen_dir() / "dmt-cli"
    flat = base / "dmt_cli.py"
    path = flat if flat.is_file() else base / "dmt_cli" / "__init__.py"
    existing = sys.modules.get("dmt_cli")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_cli")


def _write_project(project):
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str((project / "dev.duckdb").resolve())
    (project / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n",
        encoding="utf-8",
    )
    return db_path


def _run(main, verb_args, project, capsys):
    argv = list(verb_args) + [
        "--project-dir", str(project),
        "--profiles-dir", str(project),
    ]
    code = main(argv)
    out = capsys.readouterr()
    return code, out.out + out.err


def test_cs_rev_001_import_compiles_and_plan_is_empty(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project = tmp_path / "project"
    project.mkdir()
    db_path = _write_project(project)

    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "CREATE TABLE main.customer ("
            "id BIGINT PRIMARY KEY, "
            "name VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.orders ("
            "id BIGINT PRIMARY KEY, "
            "customer_id BIGINT REFERENCES main.customer(id), "
            "amount DECIMAL(12,2))"
        )
    finally:
        con.close()

    dmt_cli = _load_dmt_cli()
    main = dmt_cli.main

    code, output = _run(
        main,
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"],
        project,
        capsys,
    )
    assert code == 0, output

    out_dir = project / "models" / "imported"
    written = sorted(p for p in out_dir.rglob("*.yml") if p.is_file())
    assert written, "import wrote no model files: " + output
    all_text = "\n".join(p.read_text(encoding="utf-8") for p in written)
    assert "customer" in all_text
    assert "orders" in all_text

    # The imported model files compile.
    code, output = _run(main, ["compile"], project, capsys)
    assert code == 0, output
    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file(), output
    manifest_text = manifest_path.read_text(encoding="utf-8")
    json.loads(manifest_text)
    assert "customer" in manifest_text
    assert "orders" in manifest_text

    # The plan against the same database contains no steps.
    code, output = _run(main, ["plan"], project, capsys)
    assert code == 0, output
    plan_path = project / "target" / "plan.json"
    assert plan_path.is_file(), output
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if isinstance(plan, dict) and "steps" in plan:
        assert plan["steps"] == [], plan["steps"]
    if isinstance(plan, dict) and "changes" in plan:
        assert plan["changes"] == [], plan["changes"]

    code, output = _run(main, ["plan", "--detailed-exitcode"], project, capsys)
    assert code == 0, output