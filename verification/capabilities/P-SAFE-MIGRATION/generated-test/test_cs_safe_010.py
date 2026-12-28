# hotdocs-criterion: sha256:79bcee57c713b4b89c62c84f09e730214d9ba08b3c18af32076e1e82f35010fe
"""CS-SAFE-010: a domain with two checks and an entity with two checks on
one column converge on duckdb and postgres, and every check is enforced
(issue #41: DuckDB gives both checks on a column one name)."""

import os
import uuid

import pytest

import deploy_task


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


def _write_project(project_dir, output_lines):
    project_dir = str(project_dir)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            + "".join("      " + line + "\n" for line in output_lines)
        )
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    with open(os.path.join(models, "score.yml"), "w") as fh:
        fh.write(MODEL_YML)


def _run(capfd, project_dir, *args):
    project_dir = str(project_dir)
    capfd.readouterr()
    argv = list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _apply_and_plan(capfd, project_dir):
    code, out = _run(capfd, project_dir, "apply")
    assert code == 0, out
    assert "Converged" in out, out
    code, out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, out


def test_cs_safe_010_duckdb(tmp_path, capfd):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    db_path = str(project_dir / "dev.duckdb")
    _write_project(
        project_dir,
        [
            "type: duckdb",
            "path: " + repr(db_path).replace("'", '"') if False else "path: '" + db_path.replace("'", "''") + "'",
            "schema: main",
        ],
    )

    _apply_and_plan(capfd, project_dir)

    con = duckdb.connect(database=db_path)
    try:
        for row in BAD_ROWS:
            sql = "INSERT INTO main.score VALUES (" + ", ".join(str(v) for v in row) + ")"
            with pytest.raises(duckdb.Error):
                con.execute(sql)
        # Sanity: the table exists and a conforming row is accepted.
        con.execute("INSERT INTO main.score VALUES (1, 5, 5)")
        assert con.execute("SELECT count(*) FROM main.score").fetchall()[0][0] == 1
    finally:
        con.close()


def test_cs_safe_010_postgres(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_010_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write_project(
        project_dir,
        [
            "type: postgres",
            "dsn: '" + dsn.replace("'", "''") + "'",
            "schema: " + schema,
        ],
    )

    try:
        _apply_and_plan(capfd, project_dir)

        con = psycopg.connect(dsn, autocommit=True)
        try:
            rel = '"' + schema + '".score'
            for row in BAD_ROWS:
                sql = "INSERT INTO " + rel + " VALUES (" + ", ".join(str(v) for v in row) + ")"
                with pytest.raises(psycopg.Error):
                    con.execute(sql)
            # Sanity: the table exists and a conforming row is accepted.
            con.execute("INSERT INTO " + rel + " VALUES (1, 5, 5)")
            assert con.execute("SELECT count(*) FROM " + rel).fetchall()[0][0] == 1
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