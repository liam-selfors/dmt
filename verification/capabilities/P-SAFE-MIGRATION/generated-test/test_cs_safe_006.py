# hotdocs-criterion: sha256:264a7860896f80b302d49a2bfe668d6845bb2f94f9774b40565616b07a8ab3a6
"""CS-SAFE-006: changing an index's columns drops the old index before
re-creating it (issue #14), on duckdb and on postgres."""

import json
import os
import uuid

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _model_text(index_columns):
    cols = "[" + ", ".join(index_columns) + "]"
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - {name: id, type: bigint, primary_key: true}\n"
        "      - {name: amount, type: integer}\n"
        "      - {name: customer_id, type: bigint}\n"
        "    indexes:\n"
        "      - {name: ix_amt, columns: " + cols + "}\n"
    )


def _make_project(project_dir, output_lines):
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        + "".join("      " + line + "\n" for line in output_lines)
    )
    _write(project_dir / "profiles.yml", profiles)
    _write(project_dir / "models" / "orders.yml", _model_text(["amount"]))


def _run(verb, project_dir, capsys, *args):
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _normalize_ident(text):
    return text.strip().strip('"').strip("`").strip().lower()


def _duckdb_index_columns(db_path):
    import duckdb

    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT index_name, table_name, sql FROM duckdb_indexes() "
            "WHERE lower(index_name) = 'ix_amt'"
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 1, "expected exactly one ix_amt index, got " + repr(rows)
    _index_name, table_name, sql = rows[0]
    assert _normalize_ident(table_name) == "orders"
    assert sql, "duckdb_indexes() gave no SQL for ix_amt"
    open_paren = sql.index("(", sql.upper().index(" ON "))
    close_paren = sql.rindex(")")
    inner = sql[open_paren + 1:close_paren]
    return [_normalize_ident(part) for part in inner.split(",") if part.strip()]


def _postgres_index_columns(dsn, schema):
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as con:
        rows = con.execute(
            "SELECT t.relname, a.attname "
            "FROM pg_index i "
            "JOIN pg_class c ON c.oid = i.indexrelid "
            "JOIN pg_class t ON t.oid = i.indrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "JOIN LATERAL unnest(i.indkey::smallint[]) WITH ORDINALITY AS k(attnum, ord) ON true "
            "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum "
            "WHERE n.nspname = %s AND c.relname = 'ix_amt' "
            "ORDER BY k.ord",
            [schema],
        ).fetchall()
    assert rows, "ix_amt not found in schema " + repr(schema)
    assert {r[0] for r in rows} == {"orders"}, rows
    return [r[1].lower() for r in rows]


def _scenario(project_dir, capsys):
    code1, out1 = _run("apply", project_dir, capsys)
    assert code1 == 0, "first apply exited " + repr(code1) + ":\n" + out1

    _write(project_dir / "models" / "orders.yml", _model_text(["amount", "customer_id"]))

    code2, out2 = _run("apply", project_dir, capsys)
    assert code2 == 0, "second apply exited " + repr(code2) + ":\n" + out2

    code3, out3 = _run("plan", project_dir, capsys, "--detailed-exitcode")
    assert code3 == 0, "plan --detailed-exitcode exited " + repr(code3) + ":\n" + out3


def test_cs_safe_006_duckdb(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = project_dir / "dev.duckdb"
    _make_project(
        project_dir,
        [
            "type: duckdb",
            "path: " + json.dumps(str(db_path.resolve())),
            "schema: main",
        ],
    )
    _scenario(project_dir, capsys)
    assert _duckdb_index_columns(db_path) == ["amount", "customer_id"]


def test_cs_safe_006_postgres(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    import psycopg

    schema = "dmt_cs_safe_006_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _make_project(
        project_dir,
        [
            "type: postgres",
            "dsn: " + json.dumps(dsn),
            "schema: " + schema,
        ],
    )
    try:
        _scenario(project_dir, capsys)
        assert _postgres_index_columns(dsn, schema) == ["amount", "customer_id"]
    finally:
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')