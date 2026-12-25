# hotdocs-criterion: sha256:c80597b8ce07da2d7799214c71466136e64ae89f55e05d7ea4f878ec16d1bff6
import json
import os
import re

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
        "name: shop\n" + "config-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
    write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n",
    )
    write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: \"ref('customer')\"\n",
    )
    return db_path


def run(verb_args, project_dir, capsys):
    capsys.readouterr()
    code = deploy_task.main(
        list(verb_args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def test_cs_ri_001_duckdb_orphan_fails_fk_test(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = build_project(project_dir)

    code, output = run(["apply"], project_dir, capsys)
    assert code == 0, output

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
        # No customer row with id 99: an orphan order.
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 99)")
    finally:
        con.close()

    code, output = run(["test"], project_dir, capsys)
    assert code == 1, output

    results_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(results_path), output
    with open(results_path, encoding="utf-8") as fh:
        run_results = json.load(fh)
    assert run_results["command"] == "test"
    assert run_results["status"] == "fail"

    failing = [r for r in run_results["results"] if field(r, "status") != "pass"]
    assert len(failing) == 1, failing
    result = failing[0]
    assert field(result, "status") == "fail"
    assert field(result, "kind") == "foreign_key"
    assert field(result, "unique_id") == "entity.shop.orders"
    assert field(result, "mode") == "test"
    assert field(result, "failures") == 1

    constraint = field(result, "constraint")
    assert constraint
    assert constraint in output, output
    assert field(result, "name") in output, output
    assert re.search(r"(?<![0-9])1(?![0-9])", output), output