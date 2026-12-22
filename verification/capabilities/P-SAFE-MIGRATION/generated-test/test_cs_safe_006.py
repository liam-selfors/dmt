# hotdocs-criterion: sha256:f090cbf15d331b4094705ed90c6758fa33ebd656bd906019e05ea6638df0566c
"""CS-SAFE-006: changing an index's columns drops the old index before
creating the new one, on duckdb and on postgres (issue #14)."""

import os
import re
import uuid

import pytest

import deploy_task


PROFILE_NAME = "shop"


def _model_yaml(index_columns):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - {name: id, type: bigint, primary_key: true}\n"
        "      - {name: amount, type: integer}\n"
        "      - {name: customer_id, type: bigint}\n"
        "    indexes:\n"
        "      - {name: ix_amt, columns: [" + ", ".join(index_columns) + "]}\n"
    )


def _write_project(project_dir, output_lines):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    profiles = (
        PROFILE_NAME + ":\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for line in output_lines:
        profiles += "      " + line + "\n"
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "orders.yml").write_text(_model_yaml(["amount"]), encoding="utf-8")


def _yaml_str(value):
    # Double-quoted YAML scalar, escaping backslashes and double quotes.
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _run(capsys, project_dir, verb, *args):
    capsys.readouterr()
    code = deploy_task.main(
        [verb]
        + list(args)
        + ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]
    )
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _duckdb_index_columns(db_path):
    import duckdb

    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT index_name, table_name, sql FROM duckdb_indexes()"
        ).fetchall()
    finally:
        con.close()
    matches = [r for r in rows if str(r[0]).lower() == "ix_amt"]
    assert len(matches) == 1, "expected exactly one ix_amt, got " + repr(rows)
    name, table, sql = matches[0]
    assert str(table).lower() == "orders", repr(matches[0])
    on_pos = sql.upper().find(" ON ")
    assert on_pos >= 0, repr(sql)
    rest = sql[on_pos:]
    open_pos = rest.find("(")
    close_pos = rest.rfind(")")
    assert open_pos >= 0 and close_pos > open_pos, repr(sql)
    inner = rest[open_pos + 1:close_pos]
    cols = [c.strip().strip('"').strip().lower() for c in inner.split(",")]
    return cols


def _postgres_index_columns(dsn, schema):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as con:
        rows = con.execute(
            "SELECT i.relname, t.relname, a.attname, k.ord "
            "FROM pg_index x "
            "JOIN pg_class i ON i.oid = x.indexrelid "
            "JOIN pg_class t ON t.oid = x.indrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "CROSS JOIN LATERAL unnest(x.indkey::int2[]) WITH ORDINALITY AS k(attnum, ord) "
            "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum "
            "WHERE n.nspname = %s AND i.relname = 'ix_amt' "
            "ORDER BY k.ord",
            [schema],
        ).fetchall()
    assert rows, "ix_amt not found in schema " + repr(schema)
    tables = {r[1] for r in rows}
    assert tables == {"orders"}, repr(rows)
    return [r[2] for r in rows]


def _drop_pg_schema(dsn, schema):
    try:
        import psycopg
    except ImportError:
        return
    with psycopg.connect(dsn, autocommit=True) as con:
        con.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_006_index_columns_change_drops_then_creates(adapter, tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    schema = None
    dsn = None
    if adapter == "duckdb":
        db_path = project_dir / "dev.duckdb"
        output_lines = [
            "type: duckdb",
            "path: " + _yaml_str(str(db_path.resolve())),
            "schema: main",
        ]
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pytest.importorskip("psycopg")
        schema = "dmt_cs_safe_006_" + uuid.uuid4().hex[:12]
        output_lines = [
            "type: postgres",
            "dsn: " + _yaml_str(dsn),
            "schema: " + schema,
        ]

    _write_project(project_dir, output_lines)

    try:
        code1, out1 = _run(capsys, project_dir, "apply")
        assert code1 == 0, "first apply exited " + repr(code1) + ":\n" + out1

        (project_dir / "models" / "orders.yml").write_text(
            _model_yaml(["amount", "customer_id"]), encoding="utf-8"
        )

        code2, out2 = _run(capsys, project_dir, "apply")
        assert code2 == 0, "second apply exited " + repr(code2) + ":\n" + out2

        code3, out3 = _run(capsys, project_dir, "plan", "--detailed-exitcode")
        assert code3 == 0, "plan exited " + repr(code3) + ":\n" + out3

        if adapter == "duckdb":
            cols = _duckdb_index_columns(db_path)
        else:
            cols = _postgres_index_columns(dsn, schema)
        assert cols == ["amount", "customer_id"], repr(cols)
    finally:
        if adapter == "postgres" and schema is not None:
            _drop_pg_schema(dsn, schema)