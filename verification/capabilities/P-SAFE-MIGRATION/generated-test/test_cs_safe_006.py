# hotdocs-criterion: sha256:d36bbcf6400ccebf1b20a63bb31b8371f6d2e504a962d91173fc412c3ceb460f
import json
import os
import uuid
from pathlib import Path

import pytest

import catalog_introspector
import conformance_task
import connectors
import dependency_graph
import deploy_executor
import deploy_task
import dialect_bigquery
import dialect_databricks
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_snowflake
import dialect_tsql
import diff_engine
import migration_planner
import type_system


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _q(value):
    # JSON strings are valid YAML double-quoted scalars.
    return json.dumps(value)


def _write_project(project, adapter, schema_name, dsn):
    (project / "models").mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    if adapter == "duckdb":
        output = (
            "      type: duckdb\n"
            "      path: " + _q(str(project / "dev.duckdb")) + "\n"
            "      schema: main\n"
        )
    else:
        output = (
            "      type: postgres\n"
            "      dsn: " + _q(dsn) + "\n"
            "      schema: " + _q(schema_name) + "\n"
        )
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n" + output,
        encoding="utf-8",
    )


def _write_model(project, index_columns):
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: amount\n"
        "        type: integer\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "    indexes:\n"
        "      - name: ix_amt\n"
        "        columns: [" + ", ".join(index_columns) + "]\n"
    )
    (project / "models" / "orders.yml").write_text(text, encoding="utf-8")


def _run(capsys, project, *args):
    argv = list(args) + ["--project-dir", str(project), "--profiles-dir", str(project)]
    code = deploy_task.main(argv)
    out = capsys.readouterr()
    return code, out.out + out.err


def _clean_ident(text):
    text = text.strip()
    if "." in text:
        text = text.split(".")[-1]
    return text.strip().strip('"').strip("`").strip("[]").strip().lower()


def _duckdb_index_columns(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        cur = con.execute(
            "SELECT index_name, table_name, sql, expressions FROM duckdb_indexes() "
            "WHERE lower(index_name) = 'ix_amt'"
        )
        rows = cur.fetchall()
    finally:
        con.close()
    assert len(rows) == 1, "expected exactly one ix_amt index, found: " + repr(rows)
    _name, table_name, sql, expressions = rows[0]
    assert str(table_name).lower() == "orders", repr(rows[0])
    cols = None
    if sql:
        upper = sql.upper()
        at = upper.find(" ON ")
        rest = sql[at:] if at >= 0 else sql
        inside = rest[rest.index("(") + 1: rest.rindex(")")]
        cols = [_clean_ident(c) for c in inside.split(",") if c.strip()]
    elif expressions is not None:
        if isinstance(expressions, (list, tuple)):
            cols = [_clean_ident(str(c)) for c in expressions]
        else:
            inner = str(expressions).strip().lstrip("[").rstrip("]")
            cols = [_clean_ident(c) for c in inner.split(",") if c.strip()]
    assert cols is not None, "could not read index columns: " + repr(rows[0])
    return cols


def _postgres_index_columns(dsn, schema_name):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as con:
        cur = con.execute(
            "SELECT t.relname, a.attname "
            "FROM pg_index i "
            "JOIN pg_class c ON c.oid = i.indexrelid "
            "JOIN pg_class t ON t.oid = i.indrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "CROSS JOIN LATERAL generate_series(0, i.indnkeyatts - 1) AS s(pos) "
            "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = i.indkey[s.pos] "
            "WHERE n.nspname = %s AND c.relname = 'ix_amt' "
            "ORDER BY s.pos",
            [schema_name],
        )
        rows = cur.fetchall()
    assert rows, "ix_amt not found in schema " + repr(schema_name)
    tables = {r[0] for r in rows}
    assert tables == {"orders"}, repr(rows)
    return [r[1].lower() for r in rows]


def _drop_schema(dsn, schema_name):
    try:
        import psycopg
    except ImportError:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute('DROP SCHEMA IF EXISTS "' + schema_name + '" CASCADE')
    except Exception:
        pass


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_006_index_column_change_drops_then_recreates(adapter, tmp_path, capsys, monkeypatch):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if adapter == "postgres" and not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")

    project = tmp_path / "project"
    project.mkdir()
    schema_name = "dmt_cs_safe_006_" + uuid.uuid4().hex[:10]
    _write_project(project, adapter, schema_name, dsn)
    _write_model(project, ["amount"])
    monkeypatch.chdir(project)

    try:
        code1, out1 = _run(capsys, project, "apply")
        assert code1 == 0, "first apply exited " + repr(code1) + ":\n" + out1

        _write_model(project, ["amount", "customer_id"])

        code2, out2 = _run(capsys, project, "apply")
        assert code2 == 0, "second apply exited " + repr(code2) + ":\n" + out2

        code3, out3 = _run(capsys, project, "plan", "--detailed-exitcode")
        assert code3 == 0, "plan --detailed-exitcode exited " + repr(code3) + ":\n" + out3

        if adapter == "duckdb":
            cols = _duckdb_index_columns(project / "dev.duckdb")
        else:
            cols = _postgres_index_columns(dsn, schema_name)
        assert cols == ["amount", "customer_id"], "ix_amt columns: " + repr(cols)
    finally:
        if adapter == "postgres":
            _drop_schema(dsn, schema_name)