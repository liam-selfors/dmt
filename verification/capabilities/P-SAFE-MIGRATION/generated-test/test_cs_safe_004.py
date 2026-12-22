# hotdocs-criterion: sha256:af163687a3fbe5dba586e554c1af1e23e6acc134d96fe235945235ebfd7a3fc9
import json
import os
import sys
import uuid

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model_text(check_expression):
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


def _make_project(project_dir, dsn, schema):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n",
    )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    _write(
        os.path.join(project_dir, "models", "time_entry.yml"),
        _model_text("hours > 0 and hours <= 24"),
    )


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    rc = deploy_task.main(argv)
    sys.stdout.flush()
    sys.stderr.flush()
    captured = capfd.readouterr()
    return rc, (captured.out or "") + (captured.err or "")


def test_cs_safe_004_preflight_refuses_check_violated_by_existing_rows(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_004_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _make_project(str(project_dir), dsn, schema)

    conn = psycopg.connect(dsn, autocommit=True)
    try:
        rc, out = _run(capfd, project_dir, "apply")
        assert rc == 0, "initial apply failed:\n" + out

        conn.execute(
            "INSERT INTO " + schema + ".time_entry (id, hours) VALUES (1, 22)"
        )

        _write(
            os.path.join(str(project_dir), "models", "time_entry.yml"),
            _model_text("hours > 0 and hours <= 20"),
        )

        plan_rc, plan_out = _run(capfd, project_dir, "plan", "--preflight")
        assert plan_rc == 1, "plan --preflight exit " + repr(plan_rc) + ":\n" + plan_out
        assert "1 existing rows violate" in plan_out, plan_out

        apply_rc, apply_out = _run(capfd, project_dir, "apply", "--preflight")
        assert apply_rc == 2, (
            "apply --preflight exit " + repr(apply_rc) + ":\n" + apply_out
        )

        # Nothing was applied: the old check (hours <= 24) is still the one
        # in force, so a row with hours 23 is accepted.
        conn.execute(
            "INSERT INTO " + schema + ".time_entry (id, hours) VALUES (2, 23)"
        )
        rows = conn.execute(
            "SELECT id, hours FROM " + schema + ".time_entry ORDER BY id"
        ).fetchall()
        assert [tuple(r) for r in rows] == [(1, 22), (2, 23)]
    finally:
        try:
            conn.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            conn.close()