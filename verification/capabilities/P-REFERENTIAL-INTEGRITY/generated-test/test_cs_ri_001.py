# hotdocs-criterion: sha256:7eaf7f35e03ea3a3ced214e5592c29c87c35d8d451d7f825c74420e9e6a903b2
"""CS-RI-001: on duckdb a foreign key resolves to enforcement "test" by
default, so an orphan row in orders makes `dmt test` exit 1 with one
failing test that names the foreign key and reports 1 violating row."""

import json
from pathlib import Path

import pytest

import conformance_task
import connectors
import deploy_task
import dialect_bigquery
import dialect_core
import dialect_databricks
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_snowflake
import dialect_tsql
import integrity_tests
import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
)


def write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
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
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL, encoding="utf-8")
    return db_path


def dmt(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    return deploy_task.main(argv)


def test_cs_ri_001_orphan_row_fails_foreign_key_integrity_test(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    db_path = write_project(project_dir)

    rc = dmt("apply", project_dir)
    applied = capsys.readouterr()
    assert rc == 0, "apply failed:\n" + applied.out + "\n" + applied.err

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id, email) VALUES (1, 'a@example.com')")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (10, 1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (11, 999999)")
    finally:
        con.close()

    rc = dmt("test", project_dir)
    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err
    assert rc == 1, "expected exit 1, got " + repr(rc) + ":\n" + output

    run_results_path = project_dir / "target" / "run_results.json"
    assert run_results_path.is_file(), "run_results.json not written"
    run_results = json.loads(run_results_path.read_text(encoding="utf-8"))
    assert field(run_results, "command") == "test"
    assert field(run_results, "status") == "fail"

    results = field(run_results, "results")
    failing = [r for r in results if field(r, "status") == "fail"]
    assert len(failing) == 1, "expected exactly one failing test: " + repr(results)

    failed = failing[0]
    assert field(failed, "kind") == "foreign_key"
    assert field(failed, "mode") == "test"
    assert field(failed, "unique_id").startswith("entity.")
    assert field(failed, "unique_id").endswith(".orders")

    constraint = field(failed, "constraint")
    assert constraint, "failing test does not name its constraint"
    assert constraint in field(failed, "name"), (
        "test name " + repr(field(failed, "name")) + " does not name the foreign key " + repr(constraint)
    )
    assert field(failed, "failures") == 1
    assert constraint in output, "output does not name the foreign key " + repr(constraint) + ":\n" + output

    errored = [r for r in results if field(r, "status") == "error"]
    assert errored == [], "unexpected errored tests: " + repr(errored)