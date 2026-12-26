# hotdocs-criterion: sha256:4fe1f8c278912925e5f3ba5af2540cb1dd90ee3eaa7ea5cee4361014944b0dbe
"""CS-SAFE-012: two unique keys whose column lists DuckDB names alike converge.

Given, for each of a duckdb target and a postgres target, a project with the
entity "pair" (columns id bigint primary key, a_b integer, c integer,
a integer and b_c integer) and the unique_keys uq_one on [a_b, c] and uq_two
on [a, b_c], "dmt apply" exits 0 with "Converged" in its output, and
"dmt plan --detailed-exitcode" then exits 0.
"""

import json
import os
import uuid

import pytest

import catalog_introspector  # noqa: F401
import conformance_task  # noqa: F401
import connectors  # noqa: F401
import dependency_graph  # noqa: F401
import deploy_executor  # noqa: F401
import deploy_task
import dialect_bigquery  # noqa: F401
import dialect_databricks  # noqa: F401
import dialect_duckdb  # noqa: F401
import dialect_oracle  # noqa: F401
import dialect_postgres  # noqa: F401
import dialect_redshift  # noqa: F401
import dialect_snowflake  # noqa: F401
import dialect_tsql  # noqa: F401
import diff_engine  # noqa: F401
import migration_planner  # noqa: F401
import type_system  # noqa: F401


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: pair\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "      - {name: a_b, type: integer}\n"
    "      - {name: c, type: integer}\n"
    "      - {name: a, type: integer}\n"
    "      - {name: b_c, type: integer}\n"
    "    unique_keys:\n"
    "      - {name: uq_one, columns: [a_b, c]}\n"
    "      - {name: uq_two, columns: [a, b_c]}\n"
)


def _yaml_str(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(str(value))


def _write_project(project_dir, output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            + "".join("      " + line + "\n" for line in output_lines)
        )
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    with open(os.path.join(models, "pair.yml"), "w") as f:
        f.write(MODEL_YAML)


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir",
        project_dir,
        "--profiles-dir",
        project_dir,
    ]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


@pytest.fixture(params=["duckdb", "postgres"])
def project(request, tmp_path):
    adapter = request.param
    project_dir = str(tmp_path.resolve())
    if adapter == "duckdb":
        _write_project(
            project_dir,
            [
                "type: duckdb",
                "path: " + _yaml_str(os.path.join(project_dir, "dev.duckdb")),
                "schema: main",
            ],
        )
        yield project_dir
        return

    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_safe_012_" + uuid.uuid4().hex[:12]
    _write_project(
        project_dir,
        [
            "type: postgres",
            "dsn: " + _yaml_str(dsn),
            "schema: " + _yaml_str(schema),
        ],
    )
    try:
        yield project_dir
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


def test_cs_safe_012_two_unique_keys_converge(project, capfd):
    apply_code, apply_out = _run(capfd, project, "apply")
    assert apply_code == 0, apply_out
    assert "Converged" in apply_out, apply_out

    plan_code, plan_out = _run(capfd, project, "plan", "--detailed-exitcode")
    assert plan_code == 0, plan_out