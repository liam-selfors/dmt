# hotdocs-criterion: sha256:d896a9c1f173892fc88330f77b9df86105aaff62eb95b2c7e9c57361e0de6d9e
"""CS-SAFE-010: a domain's two checks and two entity checks converge.

Given, for each of a duckdb target and a postgres target, a project with
the domain "percent" (integer, with the checks "{column} >= 0" and
"{column} <= 100") and the entity "score" with columns id bigint primary
key, n bigint, and share of the domain percent, and the entity checks
ck_a "n >= 0" and ck_b "n <= 100"; when "dmt apply" runs, then
"dmt plan --detailed-exitcode"; then the apply exits 0 and its output
contains "Converged", the plan exits 0, and inserting (1, 101, 5),
(1, -1, 5), (1, 5, 101) or (1, 5, -1) into score fails (issue #41).
"""

import os
import uuid

import pytest

import deploy_task


VIOLATING_ROWS = [(1, 101, 5), (1, -1, 5), (1, 5, 101), (1, 5, -1)]


def write_project(project_dir, output_lines):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "".join("      " + line + "\n" for line in output_lines)
    )
    (project_dir / "profiles.yml").write_text(profiles)
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    model = (
        "version: 1\n"
        + "domains:\n"
        + "  - name: percent\n"
        + "    type: integer\n"
        + "    checks:\n"
        + "      - " + '"' + "{column} >= 0" + '"' + "\n"
        + "      - " + '"' + "{column} <= 100" + '"' + "\n"
        + "entities:\n"
        + "  - name: score\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: n\n"
        + "        type: bigint\n"
        + "      - name: share\n"
        + "        domain: percent\n"
        + "    checks:\n"
        + "      - name: ck_a\n"
        + "        expression: " + '"' + "n >= 0" + '"' + "\n"
        + "      - name: ck_b\n"
        + "        expression: " + '"' + "n <= 100" + '"' + "\n"
    )
    (models / "score.yml").write_text(model)


def run_dmt(capsys, project_dir, *args):
    capsys.readouterr()
    argv = list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def check_apply_and_plan(capsys, project_dir):
    code, output = run_dmt(capsys, project_dir, "apply")
    assert code == 0, output
    assert "Converged" in output, output

    code, output = run_dmt(capsys, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, output


def test_cs_safe_010_duckdb(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "project"
    db_path = str((project_dir / "dev.duckdb").resolve()) if project_dir.exists() else str(
        (tmp_path / "project").resolve() / "dev.duckdb"
    )
    write_project(
        project_dir,
        [
            "type: duckdb",
            "path: " + repr(db_path),
            "schema: main",
        ],
    )

    check_apply_and_plan(capsys, project_dir)

    con = duckdb.connect(database=db_path)
    try:
        for row in VIOLATING_ROWS:
            with pytest.raises(duckdb.Error):
                con.execute(
                    "INSERT INTO main.score VALUES (?, ?, ?)", list(row)
                )
        # The table exists and accepts a valid row, so the failures above
        # come from the checks rather than from a missing table.
        con.execute("INSERT INTO main.score VALUES (?, ?, ?)", [1, 5, 5])
        assert con.execute("SELECT count(*) FROM main.score").fetchall()[0][0] == 1
    finally:
        con.close()


def test_cs_safe_010_postgres(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_010_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    write_project(
        project_dir,
        [
            "type: postgres",
            "dsn: " + repr(dsn),
            "schema: " + schema,
        ],
    )

    try:
        check_apply_and_plan(capsys, project_dir)

        con = psycopg.connect(dsn, autocommit=True)
        try:
            for row in VIOLATING_ROWS:
                with pytest.raises(psycopg.Error):
                    con.execute(
                        "INSERT INTO " + schema + ".score VALUES (%s, %s, %s)",
                        list(row),
                    )
            # Sanity: a valid row is accepted, so the failures above come
            # from the checks rather than from a missing table.
            con.execute(
                "INSERT INTO " + schema + ".score VALUES (%s, %s, %s)",
                [1, 5, 5],
            )
            count = con.execute(
                "SELECT count(*) FROM " + schema + ".score"
            ).fetchone()[0]
            assert count == 1
        finally:
            con.close()
    finally:
        cleanup = psycopg.connect(dsn, autocommit=True)
        try:
            cleanup.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            cleanup.close()