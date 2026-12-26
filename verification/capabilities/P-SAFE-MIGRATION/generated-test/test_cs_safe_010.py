# hotdocs-criterion: sha256:e7b3f9fb908297a6e1ac5bdd88c900b538fe71f2f1734b9c1eb20b97d9727496
"""CS-SAFE-010: a domain with two checks and an entity with two checks on
another column converge on duckdb and postgres, and every check is
enforced (issue #41: DuckDB gives both checks on a column one name)."""

import os
import uuid

import pytest

import deploy_task


BAD_ROWS = [(1, 101, 5), (1, -1, 5), (1, 5, 101), (1, 5, -1)]


def write_project(project_dir, output_lines):
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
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
    model = (
        "version: 1\n"
        + "domains:\n"
        + "  - name: percent\n"
        + "    type: integer\n"
        + "    checks:\n"
        + "      - " + repr("{column} >= 0") + "\n"
        + "      - " + repr("{column} <= 100") + "\n"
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
        + "        expression: " + repr("n >= 0") + "\n"
        + "      - name: ck_b\n"
        + "        expression: " + repr("n <= 100") + "\n"
    )
    (project_dir / "models" / "score.yml").write_text(model)


def run_dmt(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def run_scenario(capfd, project_dir):
    code, out = run_dmt(capfd, project_dir, "apply")
    assert code == 0, out
    assert "Converged" in out, out
    code, out = run_dmt(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, out


def test_cs_safe_010_duckdb(tmp_path, capfd):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = str(project_dir / "dev.duckdb")
    write_project(
        project_dir,
        [
            "type: duckdb",
            "path: " + repr(db_path),
            "schema: main",
        ],
    )

    run_scenario(capfd, project_dir)

    con = duckdb.connect(database=db_path)
    try:
        con.execute("SELECT count(*) FROM main.score").fetchall()
        for row in BAD_ROWS:
            with pytest.raises(Exception):
                con.execute(
                    "INSERT INTO main.score (id, n, share) VALUES ("
                    + str(row[0]) + ", " + str(row[1]) + ", " + str(row[2])
                    + ")"
                )
        assert con.execute("SELECT count(*) FROM main.score").fetchall()[0][0] == 0
    finally:
        con.close()


def test_cs_safe_010_postgres(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_safe_010_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    write_project(
        project_dir,
        [
            "type: postgres",
            "dsn: " + repr(dsn),
            "schema: " + schema,
        ],
    )

    try:
        run_scenario(capfd, project_dir)

        con = psycopg.connect(dsn, autocommit=True)
        try:
            rel = '"' + schema + '".score'
            con.execute("SELECT count(*) FROM " + rel).fetchall()
            for row in BAD_ROWS:
                with pytest.raises(Exception):
                    con.execute(
                        "INSERT INTO " + rel + " (id, n, share) VALUES ("
                        + str(row[0]) + ", " + str(row[1]) + ", "
                        + str(row[2]) + ")"
                    )
            assert con.execute("SELECT count(*) FROM " + rel).fetchall()[0][0] == 0
        finally:
            con.close()
    finally:
        try:
            con = psycopg.connect(dsn, autocommit=True)
            try:
                con.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
            finally:
                con.close()
        except Exception:
            pass