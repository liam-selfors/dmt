# hotdocs-criterion: sha256:73d3bbe03788f7e9aec5215c2ac35deca82a6a2379b3a50e3ca01abe511e8457
"""CS-SAFE-003: a changed entity check is planned so the reader sees the new
check and the old one, and no plan line is repeated.

Given, for each of a duckdb target and a postgres target, a project with
entity "time_entry" (id bigint primary key, hours integer) and the entity
check "hours > 0 and hours <= 24": "dmt apply" runs, then
"dmt plan --detailed-exitcode", then the check is changed to
"hours > 0 and hours <= 20" and "dmt plan --detailed-exitcode" runs again.
"""

import json
import os
import uuid
from pathlib import Path

import pytest

import deploy_task


OLD_CHECK = "hours > 0 and hours <= 24"
NEW_CHECK = "hours > 0 and hours <= 20"


def _yaml_str(value):
    # A JSON string literal is a valid YAML double-quoted scalar.
    return json.dumps(value)


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )


def _write_profiles(project_dir, adapter, pg_dsn=None, pg_schema=None):
    lines = ["shop:\n", "  target: dev\n", "  outputs:\n", "    dev:\n"]
    if adapter == "duckdb":
        db_path = str((project_dir / "dev.duckdb").resolve())
        lines.append("      type: duckdb\n")
        lines.append("      path: " + _yaml_str(db_path) + "\n")
        lines.append("      schema: main\n")
    else:
        lines.append("      type: postgres\n")
        lines.append("      dsn: " + _yaml_str(pg_dsn) + "\n")
        lines.append("      schema: " + _yaml_str(pg_schema) + "\n")
    (project_dir / "profiles.yml").write_text("".join(lines), encoding="utf-8")


def _write_model(project_dir, check_expression):
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    text = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: time_entry\n"
        + "    checks:\n"
        + "      - expression: " + _yaml_str(check_expression) + "\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: hours\n"
        + "        type: integer\n"
    )
    (models / "time_entry.yml").write_text(text, encoding="utf-8")


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, (captured.out or "") + (captured.err or "")


def _drop_pg_schema(dsn, schema):
    try:
        import psycopg
    except ImportError:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                'DROP SCHEMA IF EXISTS "' + schema.replace('"', '""') + '" CASCADE'
            )
    except Exception:
        pass


@pytest.fixture(params=["duckdb", "postgres"])
def project(request, tmp_path):
    adapter = request.param
    project_dir = tmp_path / ("proj_" + adapter)
    project_dir.mkdir()
    _write_project(project_dir)
    if adapter == "duckdb":
        _write_profiles(project_dir, "duckdb")
        _write_model(project_dir, OLD_CHECK)
        yield adapter, project_dir
        return
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    schema = "dmt_cs_safe_003_" + uuid.uuid4().hex[:10]
    _write_profiles(project_dir, "postgres", pg_dsn=dsn, pg_schema=schema)
    _write_model(project_dir, OLD_CHECK)
    try:
        yield adapter, project_dir
    finally:
        _drop_pg_schema(dsn, schema)


def test_cs_safe_003_changed_check_shows_new_and_old(project, capfd):
    adapter, project_dir = project

    apply_code, apply_out = _run(capfd, project_dir, "apply")
    assert apply_code == 0, "[" + adapter + "] apply exited " + str(apply_code) + ":\n" + apply_out
    assert "Converged" in apply_out, "[" + adapter + "] apply output lacks 'Converged':\n" + apply_out

    plan1_code, plan1_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert plan1_code == 0, (
        "[" + adapter + "] first plan exited " + str(plan1_code) + ":\n" + plan1_out
    )

    _write_model(project_dir, NEW_CHECK)

    plan2_code, plan2_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert plan2_code == 2, (
        "[" + adapter + "] second plan exited " + str(plan2_code) + ":\n" + plan2_out
    )

    step_lines = [line.rstrip("\r") for line in plan2_out.splitlines() if line.startswith("-- [")]
    assert step_lines, "[" + adapter + "] no '-- [' lines in plan output:\n" + plan2_out
    assert any("20" in line for line in step_lines), (
        "[" + adapter + "] no '-- [' line shows the new check (20):\n" + plan2_out
    )
    assert any("24" in line for line in step_lines), (
        "[" + adapter + "] no '-- [' line shows the old check (24):\n" + plan2_out
    )

    seen = set()
    duplicates = []
    for line in step_lines:
        if line in seen:
            duplicates.append(line)
        seen.add(line)
    assert not duplicates, (
        "[" + adapter + "] '-- [' lines repeated: " + repr(duplicates) + "\n" + plan2_out
    )