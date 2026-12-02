# hotdocs-criterion: sha256:38eae1192949721919b2a17267c0fb629f34a9ac671bbe3beb7dfed84e7a7721
"""CS-SAFE-002: a destructive change (dropping customer.email) is refused
without --allow-destructive (exit 2, column kept, output names the step)
and applied with it (exit 0, column gone)."""

import json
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
    "      - name: name\n"
    "        type: string\n"
    "      - name: email\n"
    "        type: string(320)\n"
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
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
)


def _write_project(project_dir):
    db_path = os.path.join(project_dir, "dev.duckdb")
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + json.dumps(db_path) + "\n"
            "      schema: main\n"
        )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    _write_model(project_dir, MODEL_WITH_EMAIL)
    return db_path


def _write_model(project_dir, text):
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as f:
        f.write(text)


def _run(verb, project_dir, extra, capfd):
    capfd.readouterr()
    argv = [verb] + list(extra) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


def _columns(db_path, table):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'main' AND lower(table_name) = ?",
            [table],
        ).fetchall()
    finally:
        con.close()
    return {r[0].lower() for r in rows}


def test_cs_safe_002_destructive_drop_refused_then_allowed(tmp_path, capfd):
    pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    db_path = _write_project(project_dir)

    # Given: the applied project
    code, output = _run("apply", project_dir, [], capfd)
    assert code == 0, output
    assert "email" in _columns(db_path, "customer")
    assert _columns(db_path, "orders"), "orders table was not created"

    # ... after customer.email is deleted from the model file
    _write_model(project_dir, MODEL_WITHOUT_EMAIL)

    # When: apply without --allow-destructive
    code, output = _run("apply", project_dir, [], capfd)

    # Then: refused by policy, column kept, output names the destructive step
    assert code == 2, output
    assert "email" in _columns(db_path, "customer")
    lowered = output.lower()
    assert "email" in lowered, output
    assert "drop" in lowered, output

    # And: with --allow-destructive it applies and the column is gone
    code, output = _run("apply", project_dir, ["--allow-destructive"], capfd)
    assert code == 0, output
    cols = _columns(db_path, "customer")
    assert "email" not in cols
    assert "id" in cols