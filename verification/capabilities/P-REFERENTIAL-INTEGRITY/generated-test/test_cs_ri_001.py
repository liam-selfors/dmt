# hotdocs-criterion: sha256:b67936897b5230c511febf16439285497511b55a05fa4fe6fb84367ff825542d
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


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: name\n"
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
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YML)
    return db_path


def run_dmt(verb, project_dir, *args):
    d = str(project_dir)
    argv = [verb] + list(args) + ["--project-dir", d, "--profiles-dir", d]
    return deploy_task.main(argv)


def test_cs_ri_001_orphan_order_fails_foreign_key_test(tmp_path, capfd):
    duckdb = pytest.importorskip("duckdb")

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    db_path = write_project(project_dir)

    rc = run_dmt("apply", project_dir)
    out, err = capfd.readouterr()
    assert rc == 0, "apply failed: " + out + err

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id, name) VALUES (1, 'alice')")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (10, 1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (11, 999)")
    finally:
        con.close()

    rc = run_dmt("test", project_dir)
    out, err = capfd.readouterr()
    output = out + err
    assert rc == 1, "expected exit 1, got " + repr(rc) + ": " + output

    results_path = project_dir / "target" / "run_results.json"
    assert results_path.is_file(), "run_results.json not written"
    run_results = json.loads(results_path.read_text())
    assert field(run_results, "command") == "test"
    results = field(run_results, "results")

    failing = [r for r in results if field(r, "status") != "pass"]
    assert len(failing) == 1, "expected exactly one failing test: " + repr(results)
    fk = failing[0]
    assert field(fk, "status") == "fail"
    assert field(fk, "kind") == "foreign_key"
    assert field(fk, "unique_id") == "entity.shop.orders"
    assert field(fk, "mode") == "test"
    assert field(fk, "failures") == 1

    constraint = field(fk, "constraint")
    assert isinstance(constraint, str) and constraint
    assert constraint in field(fk, "name")
    assert constraint in output, "output does not name the foreign key: " + output