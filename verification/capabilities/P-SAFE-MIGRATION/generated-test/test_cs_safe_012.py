# hotdocs-criterion: sha256:9636fc298714e80bb2565fff38d8350a214dcf020e0dafda471a5bc66459048d
"""CS-SAFE-012: two unique keys whose column lists DuckDB names alike converge.

Given, for each of a duckdb target and a postgres target, a project with
the entity "pair" (columns id bigint primary key, a_b integer, c integer,
a integer and b_c integer) and the unique_keys uq_one on [a_b, c] and
uq_two on [a, b_c], which DuckDB gives one name.
When "dmt apply" runs, then "dmt plan --detailed-exitcode".
Then the apply exits 0 and its output contains "Converged", and the plan
exits 0.
"""

import os
import uuid

import pytest

import deploy_task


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


def _write_project(project_dir, output_lines):
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for line in output_lines:
        profiles += "      " + line + "\n"
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    (project_dir / "models" / "pair.yml").write_text(MODEL_YML, encoding="utf-8")


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _drop_pg_schema(dsn, schema):
    try:
        import psycopg
    except ImportError:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


def _check_converges(capfd, project_dir):
    apply_code, apply_out = _run(capfd, project_dir, "apply")
    assert apply_code == 0, "apply exited " + repr(apply_code) + ":\n" + apply_out
    assert "Converged" in apply_out, "apply output lacks 'Converged':\n" + apply_out

    plan_code, plan_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert plan_code == 0, (
        "plan --detailed-exitcode exited " + repr(plan_code) + ":\n" + plan_out
    )


def test_cs_safe_012_duckdb(tmp_path, capfd):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = str((project_dir / "dev.duckdb").resolve())
    _write_project(
        project_dir,
        [
            "type: duckdb",
            "path: " + repr(db_path),
            "schema: main",
        ],
    )
    _check_converges(capfd, project_dir)


def test_cs_safe_012_postgres(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    schema = "dmt_cs_safe_012_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(
        project_dir,
        [
            "type: postgres",
            "dsn: " + repr(dsn),
            "schema: " + schema,
        ],
    )
    try:
        _check_converges(capfd, project_dir)
    finally:
        _drop_pg_schema(dsn, schema)