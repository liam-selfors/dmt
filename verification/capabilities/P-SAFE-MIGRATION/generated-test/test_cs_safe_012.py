# hotdocs-criterion: sha256:8c1570fe15002734320bcab9f9517fb8d7763fe5db62ca3650a48d7490df34d6
"""CS-SAFE-012: two unique keys that DuckDB gives one name converge.

Given, for each of a duckdb target and a postgres target, a project with
the entity "pair" (columns id bigint primary key, a_b integer, c integer,
a integer and b_c integer) and the unique_keys uq_one on [a_b, c] and
uq_two on [a, b_c], "dmt apply" exits 0 with "Converged" in its output,
and "dmt plan --detailed-exitcode" then exits 0.
"""

import json
import os
import uuid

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


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: pair\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: a_b\n"
    "        type: integer\n"
    "      - name: c\n"
    "        type: integer\n"
    "      - name: a\n"
    "        type: integer\n"
    "      - name: b_c\n"
    "        type: integer\n"
    "    unique_keys:\n"
    "      - name: uq_one\n"
    "        columns: [a_b, c]\n"
    "      - name: uq_two\n"
    "        columns: [a, b_c]\n"
)


def _write_project(project_dir, output_yaml):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev: " + output_yaml + "\n"
        )
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    with open(os.path.join(models, "pair.yml"), "w") as f:
        f.write(MODEL_YML)


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _drop_pg_schema(dsn, schema):
    try:
        import psycopg
    except Exception:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


@pytest.fixture(params=["duckdb", "postgres"])
def project(request, tmp_path):
    project_dir = str(tmp_path.resolve())
    if request.param == "duckdb":
        db_path = os.path.join(project_dir, "dev.duckdb")
        output = (
            "{type: duckdb, path: " + json.dumps(db_path) + ", schema: main}"
        )
        _write_project(project_dir, output)
        yield project_dir
        return

    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    schema = "dmt_cs_safe_012_" + uuid.uuid4().hex[:12]
    output = (
        "{type: postgres, dsn: " + json.dumps(dsn)
        + ", schema: " + schema + "}"
    )
    _write_project(project_dir, output)
    try:
        yield project_dir
    finally:
        _drop_pg_schema(dsn, schema)


def test_cs_safe_012_unique_keys_duckdb_names_alike_converge(project, capfd):
    apply_code, apply_out = _run(capfd, project, "apply")
    assert apply_code == 0, apply_out
    assert "Converged" in apply_out, apply_out

    plan_code, plan_out = _run(capfd, project, "plan", "--detailed-exitcode")
    assert plan_code == 0, plan_out