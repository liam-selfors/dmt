# hotdocs-criterion: sha256:d88d149f748c8ce6704f66c1808352354a5696e2b697082496a058a39f0f70fe
"""CS-SAFE-013: adding a described nullable column to a table with rows
applies, converges, and stores the description as the column's comment
(issue #42), on both duckdb and postgres targets."""

import json
import os
import uuid

import pytest

import deploy_task


ENTITY_HEAD = (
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


def write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def run_dmt(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    try:
        code = deploy_task.main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def make_project(project_dir, output):
    write(os.path.join(project_dir, "dmt_project.yml"),
          "name: shop\nconfig-version: 1\n")
    profiles = {"shop": {"target": "dev", "outputs": {"dev": output}}}
    write(os.path.join(project_dir, "profiles.yml"), json.dumps(profiles, indent=2) + "\n")
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    write(os.path.join(project_dir, "models", "item.yml"), ENTITY_HEAD)


class DuckTarget:
    def __init__(self, project_dir):
        self.duckdb = pytest.importorskip("duckdb")
        self.path = os.path.join(str(project_dir), "dev.duckdb")

    def output(self):
        return {"type": "duckdb", "path": self.path, "schema": "main"}

    def insert_row(self):
        con = self.duckdb.connect(database=self.path)
        try:
            con.execute("INSERT INTO main.item (id, name) VALUES (1, 'a')")
        finally:
            con.close()

    def column_comment(self):
        con = self.duckdb.connect(database=self.path)
        try:
            rows = con.execute(
                "SELECT comment FROM duckdb_columns() "
                "WHERE schema_name = 'main' AND table_name = 'item' "
                "AND column_name = 'note'"
            ).fetchall()
        finally:
            con.close()
        assert len(rows) == 1, rows
        return rows[0][0]

    def row_count(self):
        con = self.duckdb.connect(database=self.path)
        try:
            return con.execute("SELECT count(*) FROM main.item WHERE id = 1").fetchall()[0][0]
        finally:
            con.close()

    def cleanup(self):
        pass


class PgTarget:
    def __init__(self, project_dir):
        self.dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not self.dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        self.psycopg = pytest.importorskip("psycopg")
        self.schema = "dmt_cs_safe_013_" + uuid.uuid4().hex[:12]

    def output(self):
        return {"type": "postgres", "dsn": self.dsn, "schema": self.schema}

    def _connect(self):
        return self.psycopg.connect(self.dsn, autocommit=True)

    def insert_row(self):
        with self._connect() as con:
            con.execute(
                'INSERT INTO "' + self.schema + '".item (id, name) VALUES (1, \'a\')'
            )

    def column_comment(self):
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
        assert len(rows) == 1, rows
        return rows[0][0]

    def row_count(self):
        with self._connect() as con:
            return con.execute(
                'SELECT count(*) FROM "' + self.schema + '".item WHERE id = 1'
            ).fetchall()[0][0]

    def cleanup(self):
        try:
            with self._connect() as con:
                con.execute('DROP SCHEMA IF EXISTS "' + self.schema + '" CASCADE')
        except Exception:
            pass


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_013_add_described_nullable_column(adapter, tmp_path, capfd):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    target = DuckTarget(project_dir) if adapter == "duckdb" else PgTarget(project_dir)
    try:
        make_project(str(project_dir), target.output())

        code, out = run_dmt(capfd, project_dir, "apply")
        assert code == 0, "initial apply failed:\n" + out

        target.insert_row()

        write(os.path.join(str(project_dir), "models", "item.yml"),
              ENTITY_HEAD + NOTE_COLUMN)

        code, out = run_dmt(capfd, project_dir, "apply")
        assert code == 0, "apply adding note failed:\n" + out
        assert "Converged" in out, out

        code, out = run_dmt(capfd, project_dir, "plan", "--detailed-exitcode")
        assert code == 0, "plan after apply is not empty:\n" + out

        assert target.column_comment() == "A note"
        assert target.row_count() == 1
    finally:
        target.cleanup()