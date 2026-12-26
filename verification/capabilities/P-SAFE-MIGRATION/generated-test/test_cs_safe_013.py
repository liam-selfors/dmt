# hotdocs-criterion: sha256:f35434c37f056131abba72120ed9437d69ee2a17a4b29295cbc4aed44468a5ad
"""CS-SAFE-013: adding a nullable, described column converges and sets its comment (issue #42)."""

import os
import uuid
from pathlib import Path

import pytest

import deploy_task


POSTGRES_DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")


def _model_text(with_note):
    text = (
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
    if with_note:
        text += (
            "      - name: note\n"
            "        type: string\n"
            "        description: " + '"A note"' + "\n"
        )
    return text


def _profiles_text(adapter, project_dir, pg_schema):
    if adapter == "duckdb":
        db_path = str(Path(project_dir) / "dev.duckdb")
        output = (
            "      type: duckdb\n"
            "      path: " + repr(db_path) + "\n"
            "      schema: main\n"
        )
    else:
        dsn = os.environ[POSTGRES_DSN_VAR]
        output = (
            "      type: postgres\n"
            "      dsn: " + repr(dsn) + "\n"
            "      schema: " + pg_schema + "\n"
        )
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n" + output
    )


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    code = deploy_task.main(
        [verb] + list(args) + ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]
    )
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _duckdb_execute(project_dir, sql, fetch=False):
    import duckdb

    con = duckdb.connect(database=str(Path(project_dir) / "dev.duckdb"))
    try:
        cur = con.execute(sql)
        return cur.fetchall() if fetch else None
    finally:
        con.close()


def _pg_execute(sql, params=None, fetch=False):
    import psycopg

    with psycopg.connect(os.environ[POSTGRES_DSN_VAR], autocommit=True) as con:
        with con.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall() if fetch else None


def _insert_row(adapter, project_dir, pg_schema):
    if adapter == "duckdb":
        _duckdb_execute(project_dir, "INSERT INTO main.item (id, name) VALUES (1, 'a')")
    else:
        _pg_execute('INSERT INTO "' + pg_schema + '".item (id, name) VALUES (1, %s)', ["a"])


def _note_comment(adapter, project_dir, pg_schema):
    if adapter == "duckdb":
        rows = _duckdb_execute(
            project_dir,
            "SELECT comment FROM duckdb_columns() "
            "WHERE schema_name = 'main' AND table_name = 'item' AND column_name = 'note'",
            fetch=True,
        )
    else:
        rows = _pg_execute(
            "SELECT col_description(c.oid, a.attnum) "
            "FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "JOIN pg_attribute a ON a.attrelid = c.oid "
            "WHERE n.nspname = %s AND c.relname = 'item' AND a.attname = 'note' "
            "AND NOT a.attisdropped",
            [pg_schema],
            fetch=True,
        )
    assert rows, "column item.note not found in the database"
    assert len(rows) == 1
    return rows[0][0]


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_013_added_nullable_column_gets_comment(adapter, tmp_path, capfd):
    pg_schema = None
    if adapter == "postgres":
        if not os.environ.get(POSTGRES_DSN_VAR):
            pytest.skip(POSTGRES_DSN_VAR + " is not set")
        pg_schema = "dmt_cs_safe_013_" + uuid.uuid4().hex[:12]

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(project_dir / "profiles.yml", _profiles_text(adapter, str(project_dir), pg_schema))
    _write(project_dir / "models" / "item.yml", _model_text(with_note=False))

    try:
        # Given: the project applied, and the row (1, 'a') inserted.
        code, output = _run(capfd, project_dir, "apply")
        assert code == 0, "initial apply failed:\n" + output
        _insert_row(adapter, project_dir, pg_schema)

        # When: the nullable string column note with description "A note" is added.
        _write(project_dir / "models" / "item.yml", _model_text(with_note=True))
        apply_code, apply_output = _run(capfd, project_dir, "apply")
        plan_code, plan_output = _run(capfd, project_dir, "plan", "--detailed-exitcode")

        # Then
        assert apply_code == 0, "apply exited " + repr(apply_code) + ":\n" + apply_output
        assert "Converged" in apply_output, apply_output
        assert plan_code == 0, "plan exited " + repr(plan_code) + ":\n" + plan_output
        assert _note_comment(adapter, project_dir, pg_schema) == "A note"
    finally:
        if adapter == "postgres":
            try:
                _pg_execute('DROP SCHEMA IF EXISTS "' + pg_schema + '" CASCADE')
            except Exception:
                pass