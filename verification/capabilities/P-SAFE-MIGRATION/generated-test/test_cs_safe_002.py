# hotdocs-criterion: sha256:ec8ed4baf480aa407ffe4d75bd3a606ae44da76867a3bba65b54cd3a757a71b5
import os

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


MODEL_WITH_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "      - name: full_name\n"
    "        type: string\n"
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

MODEL_WITHOUT_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: full_name\n"
    "        type: string\n"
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


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(project_dir):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    _write(os.path.join(project_dir, "models", "shop.yml"), MODEL_WITH_EMAIL)
    return db_path


def _run(capfd, project_dir, *args):
    capfd.readouterr()
    argv = list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, (captured.out or "") + (captured.err or "")


def _customer_columns(db_path):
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


def test_cs_safe_002_drop_column_requires_allow_destructive(tmp_path, capfd):
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = _make_project(project_dir)

    # Given: the applied project
    code, out = _run(capfd, project_dir, "apply")
    assert code == 0, out
    cols = _customer_columns(db_path)
    assert "email" in cols, cols

    # ... after customer.email is deleted from the model file
    _write(os.path.join(project_dir, "models", "shop.yml"), MODEL_WITHOUT_EMAIL)

    # When: apply without --allow-destructive
    code, out = _run(capfd, project_dir, "apply")

    # Then: exits 2, column still present, output names the destructive step
    assert code == 2, out
    cols = _customer_columns(db_path)
    assert "email" in cols, cols
    named = [
        line for line in out.splitlines()
        if "email" in line.lower() and "drop" in line.lower()
    ]
    assert named, "output does not name the destructive drop of email:\n" + out

    # And: with --allow-destructive it exits 0 and the column is gone
    code, out = _run(capfd, project_dir, "apply", "--allow-destructive")
    assert code == 0, out
    cols = _customer_columns(db_path)
    assert "email" not in cols, cols
    assert "id" in cols, cols