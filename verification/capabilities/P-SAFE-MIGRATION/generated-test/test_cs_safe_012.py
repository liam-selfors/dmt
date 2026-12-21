# hotdocs-criterion: sha256:b8f9315aab2a75f192eb8b15273df3e62be49f4850a57a87ca9f242d6302eed2
"""CS-SAFE-012: two unique keys that DuckDB gives one name converge.

Given, for each of a duckdb target and a postgres target, a project with
the entity "pair" (columns id bigint primary key, a_b integer, c integer,
a integer and b_c integer) and the unique_keys uq_one on [a_b, c] and
uq_two on [a, b_c], "dmt apply" then "dmt plan --detailed-exitcode":
the apply exits 0 with "Converged" in its output and the plan exits 0.
"""

import json
import os
import uuid

import pytest

import deploy_task


def _q(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(value)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_project(project_dir, output_lines):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "".join("      " + line + "\n" for line in output_lines)
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles)
    model = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: pair\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: a_b\n"
        + "        type: integer\n"
        + "      - name: c\n"
        + "        type: integer\n"
        + "      - name: a\n"
        + "        type: integer\n"
        + "      - name: b_c\n"
        + "        type: integer\n"
        + "    unique_keys:\n"
        + "      - name: uq_one\n"
        + "        columns: [a_b, c]\n"
        + "      - name: uq_two\n"
        + "        columns: [a, b_c]\n"
    )
    _write(os.path.join(project_dir, "models", "pair.yml"), model)


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir",
        project_dir,
        "--profiles-dir",
        project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _apply_then_plan(capfd, project_dir):
    apply_code, apply_out = _run(capfd, project_dir, "apply")
    assert apply_code == 0, "apply exited " + repr(apply_code) + ":\n" + apply_out
    assert "Converged" in apply_out, "apply output lacks Converged:\n" + apply_out

    plan_code, plan_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert plan_code == 0, "plan exited " + repr(plan_code) + ":\n" + plan_out


def test_cs_safe_012_duckdb(tmp_path, capfd):
    project_dir = str(tmp_path.resolve())
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write_project(
        project_dir,
        [
            "type: duckdb",
            "path: " + _q(db_path),
            "schema: main",
        ],
    )
    _apply_then_plan(capfd, project_dir)


def test_cs_safe_012_postgres(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_012_" + uuid.uuid4().hex[:10]
    project_dir = str(tmp_path.resolve())
    _write_project(
        project_dir,
        [
            "type: postgres",
            "dsn: " + _q(dsn),
            "schema: " + _q(schema),
        ],
    )
    try:
        _apply_then_plan(capfd, project_dir)
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass