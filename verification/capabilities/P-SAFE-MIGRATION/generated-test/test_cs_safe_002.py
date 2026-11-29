# hotdocs-criterion: sha256:788d68253cb7f58ada1af6e5b01003b7f68624054ad57a8395c9df226cd6e084
import json

import pytest

import catalog_introspector
import conformance_task
import connectors
import dependency_graph
import deploy_executor
import deploy_task
import dialect_bigquery
import dialect_databricks
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_snowflake
import dialect_tsql
import diff_engine
import migration_planner
import type_system


CUSTOMER_WITH_EMAIL = (
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "      - name: full_name\n"
    "        type: string\n"
)

CUSTOMER_WITHOUT_EMAIL = (
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: full_name\n"
    "        type: string\n"
)

ORDERS = (
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
)


def write_model(project_dir, customer_block):
    text = "version: 1\n" + "entities:\n" + customer_block + ORDERS
    (project_dir / "models" / "shop.yml").write_text(text)


def make_project(project_dir):
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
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
    (project_dir / "profiles.yml").write_text(profiles)
    write_model(project_dir, CUSTOMER_WITH_EMAIL)
    return db_path


def run(verb, project_dir, *extra):
    argv = [verb] + list(extra) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    return deploy_task.main(argv)


def customer_columns(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_name) = 'customer' AND lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]).lower() for r in rows}


def test_cs_safe_002_drop_column_refused_without_allow_destructive(tmp_path, monkeypatch, capfd):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    db_path = make_project(project_dir)
    monkeypatch.chdir(project_dir)

    # Given that applied project
    code = run("apply", project_dir)
    first_out = capfd.readouterr()
    assert code == 0, first_out.out + first_out.err
    assert "email" in customer_columns(db_path)

    # after the column customer.email is deleted from the model file
    write_model(project_dir, CUSTOMER_WITHOUT_EMAIL)

    # When "dmt apply" runs without --allow-destructive
    code = run("apply", project_dir)
    captured = capfd.readouterr()
    output = captured.out + captured.err

    # Then it exits 2, the warehouse still has customer.email,
    # and the output names the destructive step
    assert code == 2, output
    assert "email" in customer_columns(db_path)
    assert "email" in output, output
    assert "drop" in output.lower(), output

    # and when it runs with --allow-destructive, it exits 0 and the column is gone
    code = run("apply", project_dir, "--allow-destructive")
    captured = capfd.readouterr()
    assert code == 0, captured.out + captured.err
    columns = customer_columns(db_path)
    assert "email" not in columns
    assert "id" in columns
    assert "full_name" in columns