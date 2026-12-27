# hotdocs-criterion: sha256:bdb7e869a1af9651904a06500159e09b775eb845c986f10158e4c26140cf7085
"""CS-SAFE-004: preflight finds existing rows that violate a changed check.

Given the time_entry project applied to a postgres target, a row (1, 22)
inserted into time_entry, and the check then changed to
"hours > 0 and hours <= 20", when "dmt plan --preflight" runs and then
"dmt apply --preflight", the plan exits 1 and its output contains
"1 existing row violates"; the apply exits 2 and applies nothing, so
inserting the row (2, 23) into time_entry still succeeds.
"""

import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def model_text(check_expression):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: time_entry\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: hours\n"
        "        type: integer\n"
        "    checks:\n"
        "      - expression: " + json.dumps(check_expression) + "\n"
    )


def write_project(project_dir, dsn, schema):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + json.dumps(dsn) + "\n"
            "      schema: " + json.dumps(schema) + "\n"
        )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)


def write_model(project_dir, check_expression):
    with open(os.path.join(project_dir, "models", "time_entry.yml"), "w") as f:
        f.write(model_text(check_expression))


def run(verb_args, project_dir, capfd):
    argv = list(verb_args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_cs_safe_004_preflight_reports_violations_and_apply_applies_nothing(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_004_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    write_project(str(project_dir), dsn, schema)
    write_model(str(project_dir), "hours > 0 and hours <= 24")

    table = quote_ident(schema) + ".time_entry"

    try:
        code, output = run(["apply"], project_dir, capfd)
        assert code == 0, output

        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute("INSERT INTO " + table + " (id, hours) VALUES (1, 22)")

        write_model(str(project_dir), "hours > 0 and hours <= 20")

        plan_code, plan_output = run(["plan", "--preflight"], project_dir, capfd)
        assert plan_code == 1, plan_output
        assert "1 existing row violates" in plan_output, plan_output

        apply_code, apply_output = run(["apply", "--preflight"], project_dir, capfd)
        assert apply_code == 2, apply_output

        # Nothing was applied: the old check (hours <= 24) is still the one
        # in place, so a row with hours 23 is accepted.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute("INSERT INTO " + table + " (id, hours) VALUES (2, 23)")
            rows = conn.execute(
                "SELECT id, hours FROM " + table + " ORDER BY id"
            ).fetchall()
        assert [tuple(r) for r in rows] == [(1, 22), (2, 23)]
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute("DROP SCHEMA IF EXISTS " + quote_ident(schema) + " CASCADE")
        except Exception:
            pass