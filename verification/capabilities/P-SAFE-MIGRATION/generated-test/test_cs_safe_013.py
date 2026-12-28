# hotdocs-criterion: sha256:9647097e358c7c6d5bef302ed34c8d45601b442c5fed9d6d4a9c8291664f9ed6
"""CS-SAFE-013: adding a described nullable column converges and sets its comment.

Given, for each of a duckdb target and a postgres target, a project with
the entity "item" (id bigint primary key, name string), applied, and the
row (1, 'a') inserted into item. When the nullable string column "note"
with the description "A note" is added and "dmt apply" runs, then
"dmt plan --detailed-exitcode": the apply exits 0 with "Converged" in its
output, the plan exits 0, and the comment of item.note is "A note"
(issue #42).
"""

import json
import os
import uuid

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
    "        description: \"A note\"\n"
)


def _q(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(value)


def _write_project(project_dir, output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n" + "".join("      " + line + "\n" for line in output_lines)
        )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    _write_model(project_dir, BASE_MODEL)


def _write_model(project_dir, text):
    with open(os.path.join(project_dir, "models", "item.yml"), "w") as f:
        f.write(text)


def _run(capfd, project_dir, *args):
    capfd.readouterr()
    code = deploy_task.main(
        list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    captured = capfd.readouterr()
    return code, captured.out + captured.err


class _DuckDBTarget:
    def __init__(self, project_dir):
        self.duckdb = pytest.importorskip("duckdb")
        self.path = os.path.join(project_dir, "dev.duckdb")

    def output_lines(self):
        return ["type: duckdb", "path: " + _q(self.path), "schema: main"]

    def insert_row(self):
        con = self.duckdb.connect(self.path)
        try:
            con.execute("INSERT INTO main.item (id, name) VALUES (1, 'a')")
        finally:
            con.close()

    def note_comment(self):
        con = self.duckdb.connect(self.path)
        try:
            rows = con.execute(
                "SELECT comment FROM duckdb_columns() "
                "WHERE schema_name = 'main' AND table_name = 'item' "
                "AND column_name = 'note'"
            ).fetchall()
        finally:
            con.close()
        assert len(rows) == 1, "item.note not found in the duckdb catalog"
        return rows[0][0]

    def row_count(self):
        con = self.duckdb.connect(self.path)
        try:
            return con.execute(
                "SELECT count(*) FROM main.item WHERE id = 1 AND name = 'a'"
            ).fetchall()[0][0]
        finally:
            con.close()

    def cleanup(self):
        pass


class _PostgresTarget:
    def __init__(self, project_dir):
        self.dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not self.dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        self.psycopg = pytest.importorskip("psycopg")
        self.schema = "dmt_cs_safe_013_" + uuid.uuid4().hex[:10]

    def output_lines(self):
        return ["type: postgres", "dsn: " + _q(self.dsn), "schema: " + _q(self.schema)]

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
        assert len(rows) == 1, "item.note not found in the postgres catalog"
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


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_013_described_nullable_column_converges_with_comment(
    adapter, tmp_path, capfd
):
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)

    target = _DuckDBTarget(project_dir) if adapter == "duckdb" else _PostgresTarget(project_dir)
    try:
        _write_project(project_dir, target.output_lines())

        # Given: applied, and the row (1, 'a') inserted.
        code, out = _run(capfd, project_dir, "apply")
        assert code == 0, "initial apply failed:\n" + out
        target.insert_row()

        # When: the nullable string column note with description "A note" is added.
        _write_model(project_dir, BASE_MODEL + NOTE_COLUMN)

        apply_code, apply_out = _run(capfd, project_dir, "apply")
        plan_code, plan_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")

        # Then
        assert apply_code == 0, "apply after adding note failed:\n" + apply_out
        assert "Converged" in apply_out, apply_out
        assert plan_code == 0, "plan --detailed-exitcode did not converge:\n" + plan_out
        assert target.note_comment() == "A note"
        assert target.row_count() == 1
    finally:
        target.cleanup()