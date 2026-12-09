# hotdocs-criterion: sha256:7eef0ed0d764e453586f7d84add75f94efb3004775882e095ffe1230c375153a
import json
import os
import uuid

import pytest

import deploy_task


OLD_CHECK = "hours > 0 and hours <= 24"
NEW_CHECK = "hours > 0 and hours <= 20"


def _yaml_str(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(value)


def _write_project(project_dir, output_lines, check_expression):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for key, value in output_lines:
        profiles += "      " + key + ": " + _yaml_str(value) + "\n"
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)
    _write_model(project_dir, check_expression)


def _write_model(project_dir, check_expression):
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: time_entry\n"
        "    checks:\n"
        "      - expression: " + _yaml_str(check_expression) + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: hours\n"
        "        type: integer\n"
    )
    with open(os.path.join(models, "time_entry.yml"), "w") as fh:
        fh.write(text)


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _scenario(capfd, project_dir):
    code, out = _run(capfd, project_dir, "apply")
    assert code == 0, out
    assert "Converged" in out, out

    code, out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, out

    _write_model(project_dir, NEW_CHECK)

    code, out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 2, out

    lines = [line.rstrip("\r") for line in out.splitlines()]
    step_lines = [line for line in lines if line.startswith("-- [")]
    assert any("20" in line for line in step_lines), out
    assert any("24" in line for line in step_lines), out
    duplicates = sorted({line for line in step_lines if step_lines.count(line) > 1})
    assert duplicates == [], out


def test_cs_safe_003_duckdb(tmp_path, capfd):
    project_dir = str(tmp_path.resolve())
    _write_project(
        project_dir,
        [
            ("type", "duckdb"),
            ("path", os.path.join(project_dir, "dev.duckdb")),
            ("schema", "main"),
        ],
        OLD_CHECK,
    )
    _scenario(capfd, project_dir)


def test_cs_safe_003_postgres(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_safe_003_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path.resolve())
    _write_project(
        project_dir,
        [
            ("type", "postgres"),
            ("dsn", dsn),
            ("schema", schema),
        ],
        OLD_CHECK,
    )
    try:
        _scenario(capfd, project_dir)
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')