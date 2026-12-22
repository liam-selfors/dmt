# hotdocs-criterion: sha256:e67d4203620fe1162bb7f50f1a4910f66a2b19bea82c13eca8b33688149cb95f
"""CS-SAFE-013: adding a described nullable column converges and sets its comment.

For each of a duckdb target and a postgres target: a project with entity
"item" (id bigint primary key, name string) is applied and the row
(1, 'a') inserted; then the nullable string column "note" with the
description "A note" is added, "dmt apply" runs and then
"dmt plan --detailed-exitcode". The apply exits 0 with "Converged" in its
output, the plan exits 0, and the comment of item.note in the database is
"A note" (issue #42).
"""

import json
import os
import uuid
from pathlib import Path

import pytest

import deploy_task


BASE_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: item\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: name\n"
    "        type: string\n"
)

NOTE_COLUMN = (
    "      - name: note\n"
    "        type: string\n"
    "        description: " + json.dumps("A note") + "\n"
)


def write_project(project_dir, output_lines):
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for key, value in output_lines:
        profiles += "      " + key + ": " + json.dumps(value) + "\n"
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    (project_dir / "models" / "item.yml").write_text(BASE_MODEL, encoding="utf-8")


def run_dmt(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


class DuckDBTarget:
    name = "duckdb"

    def __init__(self, project_dir):
        self.duckdb = pytest.importorskip("duckdb")
        self.project_dir = Path(project_dir)
        self.path = str(self.project_dir.resolve() / "dev.duckdb")

    def output(self):
        return [("type", "duckdb"), ("path", self.path), ("schema", "main")]

    def insert_row(self):
        con = self.duckdb.connect(database=self.path)
        try:
            con.execute("INSERT INTO main.item (id, name) VALUES (1, 'a')")
        finally:
            con.close()

    def note_comment(self):
        con = self.duckdb.connect(database=self.path)
        try:
            rows = con.execute(
                "SELECT comment FROM duckdb_columns() "
                "WHERE schema_name = 'main' AND table_name = 'item' "
                "AND column_name = 'note'"
            ).fetchall()
        finally:
            con.close()
        assert len(rows) == 1, "item.note not found in the duckdb catalog: " + repr(rows)
        return rows[0][0]

    def row_count(self):
        con = self.duckdb.connect(database=self.path)
        try:
            return con.execute(
                "SELECT count(*) FROM main.item WHERE id = 1 AND name = 'a'"
            ).fetchall()[0][0]
        finally:
            con.close()

    def cleanup(self):
        pass


class PostgresTarget:
    name = "postgres"

    def __init__(self, project_dir):
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        self.psycopg = pytest.importorskip("psycopg")
        self.dsn = dsn
        self.schema = "dmt_cs013_" + uuid.uuid4().hex[:12]

    def output(self):
        return [("type", "postgres"), ("dsn", self.dsn), ("schema", self.schema)]

    def _connect(self):
        return self.psycopg.connect(self.dsn, autocommit=True)

    def insert_row(self):
        with self._connect() as con:
            con.execute(
                'INSERT INTO "' + self.schema + '".item (id, name) VALUES (1, %s)',
                ["a"],
            )

    def note_comment(self):
        with self._connect() as con:
            rows = con.execute(
                "SELECT col_description(c.oid, a.attnum) "
                "FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "JOIN pg_attribute a ON a.attrelid = c.oid "
                "WHERE n.nspname = %s AND c.relname = 'item' "
                "AND a.attname = 'note' AND NOT a.attisdropped",
                [self.schema],
            ).fetchall()
        assert len(rows) == 1, "item.note not found in the postgres catalog: " + repr(rows)
        return rows[0][0]

    def row_count(self):
        with self._connect() as con:
            return con.execute(
                'SELECT count(*) FROM "' + self.schema + '".item '
                "WHERE id = 1 AND name = 'a'"
            ).fetchall()[0][0]

    def cleanup(self):
        try:
            with self._connect() as con:
                con.execute('DROP SCHEMA IF EXISTS "' + self.schema + '" CASCADE')
        except Exception:
            pass


@pytest.fixture(params=["duckdb", "postgres"])
def target(request, tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    if request.param == "duckdb":
        t = DuckDBTarget(project_dir)
    else:
        t = PostgresTarget(project_dir)
    write_project(project_dir, t.output())
    t.project_dir = project_dir
    yield t
    t.cleanup()


def test_cs_safe_013_added_described_column_converges_with_comment(target, capfd):
    project_dir = target.project_dir

    # Given: the project with entity "item" applied, and the row (1, 'a') inserted.
    code, out = run_dmt(capfd, project_dir, "apply")
    assert code == 0, "initial apply exited " + repr(code) + ":\n" + out
    target.insert_row()

    # When: the nullable string column "note" with description "A note" is added.
    model_path = Path(project_dir) / "models" / "item.yml"
    model_path.write_text(BASE_MODEL + NOTE_COLUMN, encoding="utf-8")

    apply_code, apply_out = run_dmt(capfd, project_dir, "apply")
    plan_code, plan_out = run_dmt(capfd, project_dir, "plan", "--detailed-exitcode")

    # Then: the apply exits 0 and its output contains "Converged".
    assert apply_code == 0, (
        "apply on " + target.name + " exited " + repr(apply_code) + ":\n" + apply_out
    )
    assert "Converged" in apply_out, (
        "apply output on " + target.name + " lacks 'Converged':\n" + apply_out
    )

    # The plan exits 0 (nothing left to change).
    assert plan_code == 0, (
        "plan --detailed-exitcode on " + target.name + " exited "
        + repr(plan_code) + ":\n" + plan_out
    )

    # The comment of item.note in the database is "A note".
    assert target.note_comment() == "A note"

    # The existing row survived the additive change.
    assert target.row_count() == 1