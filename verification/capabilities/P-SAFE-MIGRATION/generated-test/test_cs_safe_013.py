# hotdocs-criterion: sha256:b9c34a93e2a6144e06592af36f912dc84bd6a466b2478997e964c266334942e5
"""CS-SAFE-013: adding a described nullable column to a table that holds a
row applies, converges, and stores the description as the column comment
(issue #42), on duckdb and on postgres."""

import json
import os
import uuid
from pathlib import Path

import pytest

import deploy_task


MODEL_BASE = (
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

MODEL_WITH_NOTE = (
    MODEL_BASE
    + "      - name: note\n"
    + "        type: string\n"
    + "        description: " + json.dumps("A note") + "\n"
)


def _write_project(project_dir, output_yaml_lines):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "".join("      " + line + "\n" for line in output_yaml_lines)
    )
    (project_dir / "profiles.yml").write_text(profiles)
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "item.yml").write_text(MODEL_BASE)


def _run(capfd, project_dir, verb, *args):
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


class _DuckTarget:
    def __init__(self, project_dir):
        self.project_dir = Path(project_dir)
        self.path = str(self.project_dir / "dev.duckdb")

    def output_lines(self):
        return [
            "type: duckdb",
            "path: " + json.dumps(self.path),
            "schema: main",
        ]

    def insert_row(self):
        import duckdb

        con = duckdb.connect(self.path)
        try:
            con.execute("INSERT INTO main.item (id, name) VALUES (1, 'a')")
        finally:
            con.close()

    def column_comment(self):
        import duckdb

        con = duckdb.connect(self.path)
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
        import duckdb

        con = duckdb.connect(self.path)
        try:
            return con.execute("SELECT count(*) FROM main.item WHERE id = 1").fetchall()[0][0]
        finally:
            con.close()

    def cleanup(self):
        pass


class _PgTarget:
    def __init__(self, dsn):
        self.dsn = dsn
        self.schema = "dmt_cs_safe_013_" + uuid.uuid4().hex[:12]

    def _connect(self):
        import psycopg

        return psycopg.connect(self.dsn, autocommit=True)

    def output_lines(self):
        return [
            "type: postgres",
            "dsn: " + json.dumps(self.dsn),
            "schema: " + json.dumps(self.schema),
        ]

    def insert_row(self):
        with self._connect() as con:
            con.execute(
                'INSERT INTO "' + self.schema + '".item (id, name) VALUES (1, %s)',
                ("a",),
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
                (self.schema,),
            ).fetchall()
        assert len(rows) == 1, "item.note not found in the postgres catalog: " + repr(rows)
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


@pytest.fixture(params=["duckdb", "postgres"])
def target(request, tmp_path):
    if request.param == "duckdb":
        pytest.importorskip("duckdb")
        t = _DuckTarget(tmp_path)
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pytest.importorskip("psycopg")
        t = _PgTarget(dsn)
    try:
        yield t
    finally:
        t.cleanup()


def test_cs_safe_013_add_described_nullable_column(target, tmp_path, capfd):
    project_dir = tmp_path
    _write_project(project_dir, target.output_lines())

    # Given: item applied, and the row (1, 'a') inserted.
    code, out = _run(capfd, project_dir, "apply")
    assert code == 0, "initial apply failed:\n" + out
    target.insert_row()

    # When: the nullable string column "note" described "A note" is added.
    (Path(project_dir) / "models" / "item.yml").write_text(MODEL_WITH_NOTE)

    apply_code, apply_out = _run(capfd, project_dir, "apply")
    plan_code, plan_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")

    # Then
    assert apply_code == 0, "apply exited " + repr(apply_code) + ":\n" + apply_out
    assert "Converged" in apply_out, apply_out
    assert plan_code == 0, "plan exited " + repr(plan_code) + ":\n" + plan_out
    assert target.column_comment() == "A note"
    assert target.row_count() == 1