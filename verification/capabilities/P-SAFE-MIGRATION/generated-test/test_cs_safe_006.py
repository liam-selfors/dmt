# hotdocs-criterion: sha256:47d06977bbb5b1a46022d5fea30b8002f3a776ed2e7b6cdaf6f0750f3dbc90ab
"""CS-SAFE-006: changing an index's columns re-creates it (old dropped first).

Given, for each of a duckdb target and a postgres target, a project with
entity "orders" (id bigint primary key, amount integer, customer_id bigint)
and the index ix_amt on [amount]; when "dmt apply" runs, then ix_amt is
changed to [amount, customer_id] and "dmt apply" runs again, then
"dmt plan --detailed-exitcode"; then both applies exit 0, the plan exits 0,
and the target's catalog shows ix_amt on orders over amount, customer_id
in that order.
"""

import json
import os
import uuid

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


PG_ENV = "DMT_TEST_POSTGRES_DSN"


def _q(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(value)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_project(project_dir, output_lines):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for line in output_lines:
        profiles += "      " + line + "\n"
    _write(os.path.join(project_dir, "profiles.yml"), profiles)
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)


def _write_model(project_dir, index_columns):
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
    _write(os.path.join(project_dir, "models", "orders.yml"), text)


def _run(capsys, verb, project_dir, *args):
    capsys.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    out = capsys.readouterr()
    return code, out.out + out.err


def _norm_ident(text):
    return text.strip().strip('"').strip("`").strip().lower()


def _parse_index_sql_columns(sql):
    upper = sql.upper()
    pos = upper.find(" ON ")
    rest = sql[pos:] if pos >= 0 else sql
    open_paren = rest.index("(")
    close_paren = rest.rindex(")")
    inner = rest[open_paren + 1:close_paren]
    return [_norm_ident(c) for c in inner.split(",") if c.strip()]


def _duckdb_index_columns(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT index_name, table_name, sql, expressions "
            "FROM duckdb_indexes() WHERE schema_name = 'main'"
        ).fetchall()
    finally:
        con.close()
    matches = [
        r for r in rows
        if _norm_ident(str(r[0])) == "ix_amt" and _norm_ident(str(r[1])) == "orders"
    ]
    assert len(matches) == 1, "expected exactly one ix_amt on orders, got " + repr(rows)
    index_name, table_name, sql, expressions = matches[0]
    if sql:
        return _parse_index_sql_columns(sql)
    if isinstance(expressions, (list, tuple)):
        return [_norm_ident(str(e)) for e in expressions]
    text = str(expressions).strip().lstrip("[").rstrip("]")
    return [_norm_ident(c.strip().strip("'")) for c in text.split(",") if c.strip()]


def _postgres_index_columns(dsn, schema):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as con:
        with con.cursor() as cur:
            cur.execute(
                "SELECT i.indexrelid, i.indnatts "
                "FROM pg_index i "
                "JOIN pg_class ic ON ic.oid = i.indexrelid "
                "JOIN pg_class t ON t.oid = i.indrelid "
                "JOIN pg_namespace n ON n.oid = t.relnamespace "
                "WHERE n.nspname = %s AND t.relname = 'orders' "
                "AND ic.relname = 'ix_amt'",
                [schema],
            )
            rows = cur.fetchall()
            assert len(rows) == 1, "expected exactly one ix_amt on orders, got " + repr(rows)
            index_oid, natts = rows[0]
            cols = []
            for k in range(1, int(natts) + 1):
                cur.execute("SELECT pg_get_indexdef(%s, %s, true)", [index_oid, k])
                cols.append(_norm_ident(cur.fetchone()[0]))
            return cols


def _scenario(capsys, project_dir, read_columns):
    _write_model(project_dir, ["amount"])
    code1, out1 = _run(capsys, "apply", project_dir)
    assert code1 == 0, "first apply exited " + repr(code1) + ":\n" + out1

    _write_model(project_dir, ["amount", "customer_id"])
    code2, out2 = _run(capsys, "apply", project_dir)
    assert code2 == 0, "second apply exited " + repr(code2) + ":\n" + out2

    code3, out3 = _run(capsys, "plan", project_dir, "--detailed-exitcode")
    assert code3 == 0, "plan --detailed-exitcode exited " + repr(code3) + ":\n" + out3

    cols = read_columns()
    assert cols == ["amount", "customer_id"], "ix_amt columns are " + repr(cols)


def test_cs_safe_006_duckdb(tmp_path, capsys):
    pytest.importorskip("duckdb")
    project_dir = str(tmp_path.resolve())
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write_project(
        project_dir,
        ["type: duckdb", "path: " + _q(db_path), "schema: main"],
    )
    _scenario(capsys, project_dir, lambda: _duckdb_index_columns(db_path))


def test_cs_safe_006_postgres(tmp_path, capsys):
    dsn = os.environ.get(PG_ENV)
    if not dsn:
        pytest.skip(PG_ENV + " is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_safe_006_" + uuid.uuid4().hex[:10]
    project_dir = str(tmp_path.resolve())
    _write_project(
        project_dir,
        ["type: postgres", "dsn: " + _q(dsn), "schema: " + _q(schema)],
    )
    try:
        _scenario(capsys, project_dir, lambda: _postgres_index_columns(dsn, schema))
    finally:
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')