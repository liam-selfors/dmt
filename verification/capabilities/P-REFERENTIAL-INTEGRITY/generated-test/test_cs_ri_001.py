# hotdocs-criterion: sha256:bf36b998d828b26df82b96bc9bdcf13f537e5d978d4de8a763f0d54648db2b55
"""CS-RI-001: on duckdb a foreign key resolves to enforcement "test" by
default; an orphan row in orders makes "dmt test" exit 1, and the failing
test names the foreign key and reports 1 violating row."""

import json
import os

import pytest

import conformance_task  # noqa: F401
import connectors  # noqa: F401
import constraint_fixtures  # noqa: F401
import deploy_task
import dialect_bigquery  # noqa: F401
import dialect_core  # noqa: F401
import dialect_databricks  # noqa: F401
import dialect_duckdb  # noqa: F401
import dialect_oracle  # noqa: F401
import dialect_postgres  # noqa: F401
import dialect_redshift  # noqa: F401
import dialect_snowflake  # noqa: F401
import dialect_tsql  # noqa: F401
import integrity_tests  # noqa: F401
import migration_planner  # noqa: F401


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(project_dir):
    db_path = os.path.join(project_dir, "dev.duckdb")
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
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


def run_dmt(verb, project_dir, *extra):
    argv = [verb] + list(extra) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


def test_cs_ri_001_orphan_order_fails_dmt_test_on_duckdb(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = make_project(project_dir)

    rc = run_dmt("apply", project_dir)
    applied_out = capsys.readouterr()
    assert rc == 0, applied_out.out + applied_out.err

    # The foreign key resolved to "test", so duckdb does not reject an orphan.
    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (2, 99)")
    finally:
        con.close()

    rc = run_dmt("test", project_dir)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert rc == 1, output

    results_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(results_path), output
    with open(results_path, encoding="utf-8") as fh:
        run_results = json.load(fh)

    assert field(run_results, "command") == "test"
    assert field(run_results, "status") == "fail"

    results = field(run_results, "results")
    fk_failures = [
        r for r in results
        if field(r, "kind") == "foreign_key" and field(r, "status") == "fail"
    ]
    assert len(fk_failures) == 1, results
    failing = fk_failures[0]
    assert field(failing, "unique_id") == "entity.shop.orders"
    assert field(failing, "mode") == "test"
    assert field(failing, "failures") == 1

    constraint = field(failing, "constraint")
    assert constraint, failing
    assert constraint in output, output

    # No other test fails: the valid order and customer pass.
    other_failures = [
        r for r in results
        if field(r, "status") != "pass" and r is not failing
    ]
    assert other_failures == [], other_failures