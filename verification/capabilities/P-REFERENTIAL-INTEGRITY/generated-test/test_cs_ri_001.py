# hotdocs-criterion: sha256:65d8c68debac72913b094827086871b26c430ae81fb6650b6f33129be9a3ca34
"""CS-RI-001: on duckdb a foreign key resolves to enforcement "test" by
default; an orphan row in orders makes "dmt test" exit 1, with the failing
test naming the foreign key and reporting 1 violating row."""

import json
import os

import pytest

import conformance_task
import connectors
import constraint_fixtures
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


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def build_project(project_dir):
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
    write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: \"ref('customer')\"\n",
    )
    return db_path


def run(verb, project_dir, extra=()):
    argv = [verb] + list(extra) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


def test_cs_ri_001_orphan_order_fails_fk_integrity_test(tmp_path, capfd):
    duckdb = pytest.importorskip("duckdb")

    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = build_project(project_dir)

    apply_code = run("apply", project_dir)
    apply_out = capfd.readouterr()
    assert apply_code == 0, apply_out.out + apply_out.err

    # Insert an order whose customer does not exist. With enforcement "test"
    # the foreign key is not declared to duckdb, so the insert succeeds.
    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 99)")
    finally:
        con.close()

    code = run("test", project_dir)
    captured = capfd.readouterr()
    output = captured.out + captured.err
    assert code == 1, output

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path), output
    with open(rr_path, encoding="utf-8") as fh:
        run_results = json.load(fh)
    assert field(run_results, "status") == "fail"

    results = field(run_results, "results")
    failing = [r for r in results if field(r, "status") != "pass"]
    assert len(failing) == 1, failing
    fk = failing[0]
    assert field(fk, "status") == "fail"
    assert field(fk, "kind") == "foreign_key"
    assert field(fk, "unique_id") == "entity.shop.orders"
    assert field(fk, "mode") == "test"
    assert field(fk, "failures") == 1

    constraint = field(fk, "constraint")
    assert constraint
    assert constraint in field(fk, "name")
    # The command's output names the failing foreign key.
    assert constraint in output, output