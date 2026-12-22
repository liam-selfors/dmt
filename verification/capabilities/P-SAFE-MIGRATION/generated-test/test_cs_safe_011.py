# hotdocs-criterion: sha256:faaa839db0df00a40156da547fdc3a8a75a2e4f59c87b5bad54870b07ddb2254
"""CS-SAFE-011: adding and removing named entity checks converges on duckdb and postgres.

Given, for each of a duckdb target and a postgres target, a project with
the entity "score" (id bigint primary key, n bigint) and the entity checks
ck_a "n >= 0" and ck_b "n <= 100", applied, and the row (1, 5) inserted;
when ck_c "n <> 7" is added and "dmt apply --allow-destructive" then
"dmt plan --detailed-exitcode" run, then ck_b is removed and both run
again: both applies exit 0 with "Converged", both plans exit 0; after the
first, (2, 101) and (2, 7) are rejected; after the second, (2, 7) and
(2, -1) are rejected and (2, 101) is accepted; and (1, 5) is still there.
"""

import os
import uuid
from pathlib import Path

import pytest

import deploy_task


CHECK_A = ("ck_a", "n >= 0")
CHECK_B = ("ck_b", "n <= 100")
CHECK_C = ("ck_c", "n <> 7")


def write_project(project_dir, adapter, pg_schema=None):
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    if adapter == "duckdb":
        output = (
            "      type: duckdb\n"
            + "      path: " + repr(str(project_dir.resolve() / "dev.duckdb")) + "\n"
            + "      schema: main\n"
        )
    else:
        output = (
            "      type: postgres\n"
            + "      dsn: " + repr(os.environ["DMT_TEST_POSTGRES_DSN"]) + "\n"
            + "      schema: " + repr(pg_schema) + "\n"
        )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + output
    )


def write_model(project_dir, checks):
    text = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: score\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: n\n"
        + "        type: bigint\n"
        + "    checks:\n"
    )
    for name, expression in checks:
        text += "      - name: " + repr(name) + "\n"
        text += "        expression: " + repr(expression) + "\n"
    (Path(project_dir) / "models" / "score.yml").write_text(text)


def run_dmt(capfd, project_dir, verb, *args):
    capfd.readouterr()
    code = deploy_task.main(
        [verb, *args, "--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]
    )
    captured = capfd.readouterr()
    return code, captured.out + captured.err


class Warehouse:
    def __init__(self, adapter, project_dir, pg_schema=None):
        self.adapter = adapter
        self.project_dir = Path(project_dir)
        self.pg_schema = pg_schema

    def _duckdb(self):
        import duckdb

        return duckdb.connect(str(self.project_dir.resolve() / "dev.duckdb"))

    def _postgres(self):
        import psycopg

        return psycopg.connect(os.environ["DMT_TEST_POSTGRES_DSN"], autocommit=True)

    def table(self):
        if self.adapter == "duckdb":
            return "main.score"
        return '"' + self.pg_schema + '".score'

    def insert(self, row_id, n):
        """Insert a row; return True when it succeeds, False when the database rejects it."""
        sql_text = "INSERT INTO " + self.table() + " (id, n) VALUES (" + str(int(row_id)) + ", " + str(int(n)) + ")"
        if self.adapter == "duckdb":
            import duckdb

            con = self._duckdb()
            try:
                con.execute(sql_text)
                return True
            except duckdb.Error:
                return False
            finally:
                con.close()
        import psycopg

        con = self._postgres()
        try:
            con.execute(sql_text)
            return True
        except psycopg.Error:
            return False
        finally:
            con.close()

    def rows(self):
        sql_text = "SELECT id, n FROM " + self.table() + " ORDER BY id"
        if self.adapter == "duckdb":
            con = self._duckdb()
            try:
                return [tuple(r) for r in con.execute(sql_text).fetchall()]
            finally:
                con.close()
        con = self._postgres()
        try:
            return [tuple(r) for r in con.execute(sql_text).fetchall()]
        finally:
            con.close()

    def drop_schema(self):
        if self.adapter != "postgres":
            return
        con = self._postgres()
        try:
            con.execute('DROP SCHEMA IF EXISTS "' + self.pg_schema + '" CASCADE')
        finally:
            con.close()


@pytest.fixture(params=["duckdb", "postgres"])
def warehouse(request, tmp_path):
    adapter = request.param
    pg_schema = None
    if adapter == "postgres":
        if not os.environ.get("DMT_TEST_POSTGRES_DSN"):
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pytest.importorskip("psycopg")
        pg_schema = "dmt_cs_safe_011_" + uuid.uuid4().hex[:12]
    else:
        pytest.importorskip("duckdb")
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    write_project(project_dir, adapter, pg_schema)
    wh = Warehouse(adapter, project_dir, pg_schema)
    try:
        yield wh
    finally:
        wh.drop_schema()


def test_cs_safe_011_add_and_remove_named_checks(warehouse, capfd):
    project_dir = warehouse.project_dir

    # Given: score with ck_a and ck_b, applied, and the row (1, 5).
    write_model(project_dir, [CHECK_A, CHECK_B])
    code, output = run_dmt(capfd, project_dir, "apply")
    assert code == 0, output
    assert warehouse.insert(1, 5), "inserting (1, 5) into the freshly applied score failed"

    # When: ck_c is added.
    write_model(project_dir, [CHECK_A, CHECK_B, CHECK_C])
    code, output = run_dmt(capfd, project_dir, "apply", "--allow-destructive")
    assert code == 0, output
    assert "Converged" in output, output
    code, output = run_dmt(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, output

    assert not warehouse.insert(2, 101), "(2, 101) was accepted though ck_b should reject it"
    assert not warehouse.insert(2, 7), "(2, 7) was accepted though ck_c should reject it"
    assert warehouse.rows() == [(1, 5)]

    # Then ck_b is removed.
    write_model(project_dir, [CHECK_A, CHECK_C])
    code, output = run_dmt(capfd, project_dir, "apply", "--allow-destructive")
    assert code == 0, output
    assert "Converged" in output, output
    code, output = run_dmt(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, output

    assert not warehouse.insert(2, 7), "(2, 7) was accepted though ck_c should reject it"
    assert not warehouse.insert(2, -1), "(2, -1) was accepted though ck_a should reject it"
    assert warehouse.insert(2, 101), "(2, 101) was rejected though ck_b was removed"

    rows = warehouse.rows()
    assert (1, 5) in rows, rows
    assert rows == [(1, 5), (2, 101)]