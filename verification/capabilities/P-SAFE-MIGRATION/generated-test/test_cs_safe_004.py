# hotdocs-criterion: sha256:af490866c43bcfb69a33591bfb830c38981a3695cd904c891187c90569180996
"""CS-SAFE-004: preflight on postgres refuses a check that existing rows violate.

Given that time_entry project applied to a postgres target, a row (1, 22)
inserted into time_entry, and the check then changed to
"hours > 0 and hours <= 20"
When "dmt plan --preflight" runs, then "dmt apply --preflight"
Then the plan exits 1 and its output contains "1 existing rows violate";
the apply exits 2 and applies nothing, so inserting the row (2, 23) into
time_entry still succeeds.
"""

import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model_text(check_expression):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: time_entry\n"
        "    checks:\n"
        "      - expression: " + json.dumps(check_expression) + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: hours\n"
        "        type: integer\n"
    )


def _make_project(root, dsn, schema):
    _write(
        os.path.join(root, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    _write(
        os.path.join(root, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n",
    )
    os.makedirs(os.path.join(root, "models"), exist_ok=True)
    _write(
        os.path.join(root, "models", "time_entry.yml"),
        _model_text("hours > 0 and hours <= 24"),
    )


def _run(verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir",
        project_dir,
        "--profiles-dir",
        project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _qi(name):
    return '"' + name.replace('"', '""') + '"'


def test_cs_safe_004_preflight_refuses_violating_check(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_004_" + uuid.uuid4().hex[:10]
    project_dir = str(tmp_path)
    _make_project(project_dir, dsn, schema)

    relation = _qi(schema) + "." + _qi("time_entry")

    try:
        # Given: the project applied to the postgres target.
        code, out = _run(["apply"], project_dir, capfd)
        assert code == 0, "initial apply failed (" + str(code) + "):\n" + out

        # A row (1, 22) inserted into time_entry.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO " + relation + " (id, hours) VALUES (1, 22)"
            )

        # The check then changed to "hours > 0 and hours <= 20".
        _write(
            os.path.join(project_dir, "models", "time_entry.yml"),
            _model_text("hours > 0 and hours <= 20"),
        )

        # When: "dmt plan --preflight".
        plan_code, plan_out = _run(["plan", "--preflight"], project_dir, capfd)
        assert plan_code == 1, (
            "plan --preflight exited " + str(plan_code) + ":\n" + plan_out
        )
        assert "1 existing rows violate" in plan_out, plan_out

        # Then "dmt apply --preflight".
        apply_code, apply_out = _run(
            ["apply", "--preflight"], project_dir, capfd
        )
        assert apply_code == 2, (
            "apply --preflight exited " + str(apply_code) + ":\n" + apply_out
        )

        # Nothing applied: the old check (hours <= 24) still governs, so
        # inserting (2, 23) succeeds.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO " + relation + " (id, hours) VALUES (2, 23)"
            )
            rows = conn.execute(
                "SELECT id, hours FROM " + relation + " ORDER BY id"
            ).fetchall()
        assert [tuple(r) for r in rows] == [(1, 22), (2, 23)]
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute("DROP SCHEMA IF EXISTS " + _qi(schema) + " CASCADE")
        except Exception:
            pass