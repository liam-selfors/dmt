# hotdocs-criterion: sha256:2f0b95c5ad092f79c6510494162300033b7e0275f8948c021a2160b4d3d298a8
"""CS-SAFE-004: a preflight finds existing rows that violate a narrowed
check; the plan exits 1 and the apply exits 2 and applies nothing."""

import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model_text(max_hours):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: time_entry\n"
        "    checks:\n"
        "      - expression: " + repr("hours > 0 and hours <= " + str(max_hours)).replace("'", '"') + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: hours\n"
        "        type: integer\n"
    )


def _run(verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def test_cs_safe_004_preflight_refuses_violating_rows(tmp_path, capfd, monkeypatch):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    monkeypatch.chdir(tmp_path)
    schema = "dmt_cs_safe_004_" + uuid.uuid4().hex[:10]
    project_dir = tmp_path

    _write(
        os.path.join(str(project_dir), "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    _write(
        os.path.join(str(project_dir), "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + repr(dsn).replace("\\\\", "\\") + "\n"
        "      schema: " + schema + "\n",
    )
    os.makedirs(os.path.join(str(project_dir), "models"))
    model_path = os.path.join(str(project_dir), "models", "time_entry.yml")
    _write(model_path, _model_text(24))

    table = schema + ".time_entry"
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        code, out = _run(["apply"], project_dir, capfd)
        assert code == 0, out

        with conn.cursor() as cur:
            cur.execute("INSERT INTO " + table + " (id, hours) VALUES (1, 22)")

        _write(model_path, _model_text(20))

        plan_code, plan_out = _run(["plan", "--preflight"], project_dir, capfd)
        assert plan_code == 1, plan_out
        assert "1 existing rows violate" in plan_out, plan_out

        apply_code, apply_out = _run(["apply", "--preflight"], project_dir, capfd)
        assert apply_code == 2, apply_out

        # Nothing was applied: the old check (hours <= 24) is still the one
        # in force, so a row with 23 hours is still accepted.
        with conn.cursor() as cur:
            cur.execute("INSERT INTO " + table + " (id, hours) VALUES (2, 23)")
            cur.execute("SELECT id, hours FROM " + table + " ORDER BY id")
            rows = cur.fetchall()
        assert [tuple(r) for r in rows] == [(1, 22), (2, 23)]
    finally:
        try:
            with conn.cursor() as cur:
                cur.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            conn.close()