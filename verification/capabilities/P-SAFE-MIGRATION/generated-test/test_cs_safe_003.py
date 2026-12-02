# hotdocs-criterion: sha256:b19753810d4a7e2a5755ac7b35a6c8dedfb29cc5cfc8fd4d89bb67585c722666
"""CS-SAFE-003: a changed entity check shows both the new and the old
expression in the plan, with no duplicated "-- [" lines."""

import json
import os
import uuid

import pytest

import deploy_task


MODEL_TEMPLATE_HEAD = (
    "version: 1\n"
    "entities:\n"
    "  - name: time_entry\n"
    "    checks:\n"
    "      - expression: "
)
MODEL_TEMPLATE_TAIL = (
    "\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: hours\n"
    "        type: integer\n"
)


def _model_text(expression):
    return MODEL_TEMPLATE_HEAD + json.dumps(expression) + MODEL_TEMPLATE_TAIL


def _write_project(project_dir, output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for key, value in output_lines:
        profiles += "      " + key + ": " + json.dumps(value) + "\n"
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(profiles)
    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir, exist_ok=True)
    _set_check(project_dir, "hours > 0 and hours <= 24")


def _set_check(project_dir, expression):
    with open(os.path.join(project_dir, "models", "time_entry.yml"), "w") as f:
        f.write(_model_text(expression))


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
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_003_changed_check_shows_new_and_old(adapter, tmp_path, capfd):
    project_dir = str(tmp_path.resolve())
    pg_schema = None
    dsn = None
    if adapter == "duckdb":
        output = [
            ("type", "duckdb"),
            ("path", os.path.join(project_dir, "dev.duckdb")),
            ("schema", "main"),
        ]
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pg_schema = "dmt_cs003_" + uuid.uuid4().hex[:12]
        output = [
            ("type", "postgres"),
            ("dsn", dsn),
            ("schema", pg_schema),
        ]

    _write_project(project_dir, output)

    try:
        apply_code, apply_out = _run(capfd, project_dir, "apply")
        assert apply_code == 0, apply_out
        assert "Converged" in apply_out, apply_out

        plan1_code, plan1_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert plan1_code == 0, plan1_out

        _set_check(project_dir, "hours > 0 and hours <= 20")

        plan2_code, plan2_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert plan2_code == 2, plan2_out

        step_lines = [line for line in plan2_out.splitlines() if line.startswith("-- [")]
        assert any("20" in line for line in step_lines), plan2_out
        assert any("24" in line for line in step_lines), plan2_out

        duplicates = sorted({line for line in step_lines if step_lines.count(line) > 1})
        assert duplicates == [], plan2_out
    finally:
        if pg_schema is not None:
            _drop_pg_schema(dsn, pg_schema)