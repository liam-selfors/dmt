# hotdocs-criterion: sha256:0434cff7e6dc7ae855215f8cff440a0c3aed23ebbdb35554c7897acdf3a27c5e
"""CS-SAFE-010: a domain with two checks and two entity checks on one column
converge on duckdb and postgres, and every check is enforced (issue #41)."""

import json
import os
import uuid

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YML = (
    "version: 1\n"
    "domains:\n"
    "  - name: percent\n"
    "    type: integer\n"
    "    checks:\n"
    "      - \"{column} >= 0\"\n"
    "      - \"{column} <= 100\"\n"
    "entities:\n"
    "  - name: score\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: n\n"
    "        type: bigint\n"
    "      - name: share\n"
    "        domain: percent\n"
    "    checks:\n"
    "      - name: ck_a\n"
    "        expression: \"n >= 0\"\n"
    "      - name: ck_b\n"
    "        expression: \"n <= 100\"\n"
)

BAD_ROWS = [(1, 101, 5), (1, -1, 5), (1, 5, 101), (1, 5, -1)]


def write_project(project_dir, output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for key, value in output_lines:
        profiles = profiles + "      " + key + ": " + json.dumps(value) + "\n"
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "models", "score.yml"), "w") as fh:
        fh.write(MODEL_YML)


def run_dmt(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


def check_apply_and_plan(capfd, project_dir):
    code, output = run_dmt(capfd, project_dir, "apply")
    assert code == 0, output
    assert "Converged" in output, output
    code, output = run_dmt(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, output


def test_cs_safe_010_duckdb(tmp_path, capfd):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path.resolve())
    db_path = os.path.join(project_dir, "dev.duckdb")
    write_project(
        project_dir,
        [("type", "duckdb"), ("path", db_path), ("schema", "main")],
    )

    check_apply_and_plan(capfd, project_dir)

    con = duckdb.connect(db_path)
    try:
        count = con.execute("SELECT count(*) FROM main.score").fetchall()[0][0]
        assert count == 0
        for row in BAD_ROWS:
            with pytest.raises(Exception):
                con.execute(
                    "INSERT INTO main.score (id, n, share) VALUES (?, ?, ?)",
                    list(row),
                )
        count = con.execute("SELECT count(*) FROM main.score").fetchall()[0][0]
        assert count == 0
    finally:
        con.close()


def test_cs_safe_010_postgres(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    project_dir = str(tmp_path.resolve())
    schema = "dmt_cs_safe_010_" + uuid.uuid4().hex[:12]
    write_project(
        project_dir,
        [("type", "postgres"), ("dsn", dsn), ("schema", schema)],
    )

    try:
        check_apply_and_plan(capfd, project_dir)

        con = psycopg.connect(dsn, autocommit=True)
        try:
            rel = '"' + schema + '".score'
            with con.cursor() as cur:
                cur.execute("SELECT count(*) FROM " + rel)
                assert cur.fetchone()[0] == 0
            for row in BAD_ROWS:
                with pytest.raises(Exception):
                    with con.cursor() as cur:
                        cur.execute(
                            "INSERT INTO " + rel
                            + " (id, n, share) VALUES (%s, %s, %s)",
                            list(row),
                        )
            with con.cursor() as cur:
                cur.execute("SELECT count(*) FROM " + rel)
                assert cur.fetchone()[0] == 0
        finally:
            con.close()
    finally:
        con = psycopg.connect(dsn, autocommit=True)
        try:
            with con.cursor() as cur:
                cur.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            con.close()