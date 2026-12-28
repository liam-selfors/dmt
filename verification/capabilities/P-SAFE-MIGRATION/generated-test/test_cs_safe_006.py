# hotdocs-criterion: sha256:20792c4258d174764f8d4d54a7b31318e200656ed7cf1d7172d1630a92b988f1
"""CS-SAFE-006: changing an index's columns drops the old index before
creating the new one (issue #14), on duckdb and on postgres."""

import json
import os
import re
import uuid

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_ONE = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "      - {name: amount, type: integer}\n"
    "      - {name: customer_id, type: bigint}\n"
    "    indexes:\n"
    "      - {name: ix_amt, columns: [amount]}\n"
)

MODEL_TWO = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "      - {name: amount, type: integer}\n"
    "      - {name: customer_id, type: bigint}\n"
    "    indexes:\n"
    "      - {name: ix_amt, columns: [amount, customer_id]}\n"
)


def write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(project_dir, output_yaml):
    write(os.path.join(project_dir, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev: " + output_yaml + "\n",
    )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    write(os.path.join(project_dir, "models", "orders.yml"), MODEL_ONE)


def run(capsys, verb, project_dir, *args):
    capsys.readouterr()
    argv = [verb] + list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _strip_ident(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        text = text[1:-1]
    return text.lower()


def duckdb_index_columns(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT sql FROM duckdb_indexes() "
            "WHERE lower(index_name) = 'ix_amt' AND lower(table_name) = 'orders'"
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 1, "expected exactly one ix_amt on orders, got " + repr(rows)
    sql = rows[0][0]
    m = re.search(r"\bON\b[^(]*\((.*)\)", sql, re.IGNORECASE | re.DOTALL)
    assert m, "cannot parse index sql " + repr(sql)
    return [_strip_ident(c) for c in m.group(1).split(",")]


def postgres_index_columns(dsn, schema):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as con:
        cur = con.execute(
            "SELECT k.ord, a.attname "
            "FROM pg_index i "
            "JOIN pg_class ic ON ic.oid = i.indexrelid "
            "JOIN pg_class t ON t.oid = i.indrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "JOIN LATERAL unnest(i.indkey::int2[]) WITH ORDINALITY AS k(attnum, ord) ON true "
            "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum "
            "WHERE n.nspname = %s AND t.relname = 'orders' AND ic.relname = 'ix_amt' "
            "ORDER BY k.ord",
            (schema,),
        )
        rows = cur.fetchall()
    return [str(r[1]).lower() for r in rows]


def drop_pg_schema(dsn, schema):
    try:
        import psycopg
    except ImportError:
        return
    with psycopg.connect(dsn, autocommit=True) as con:
        con.execute('DROP SCHEMA IF EXISTS "' + schema.replace('"', '""') + '" CASCADE')


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_006_index_columns_change(adapter, tmp_path, capsys):
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)

    dsn = None
    schema = None
    if adapter == "duckdb":
        db_path = os.path.join(os.path.abspath(project_dir), "dev.duckdb")
        output = (
            "{type: duckdb, path: " + json.dumps(db_path) + ", schema: main}"
        )
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        schema = "dmt_cs_safe_006_" + uuid.uuid4().hex[:12]
        output = (
            "{type: postgres, dsn: " + json.dumps(dsn) + ", schema: " + schema + "}"
        )

    make_project(project_dir, output)

    try:
        code1, out1 = run(capsys, "apply", project_dir)
        assert code1 == 0, "first apply exited " + repr(code1) + ":\n" + out1

        write(os.path.join(project_dir, "models", "orders.yml"), MODEL_TWO)

        code2, out2 = run(capsys, "apply", project_dir)
        assert code2 == 0, "second apply exited " + repr(code2) + ":\n" + out2

        code3, out3 = run(capsys, "plan", project_dir, "--detailed-exitcode")
        assert code3 == 0, "plan --detailed-exitcode exited " + repr(code3) + ":\n" + out3

        if adapter == "duckdb":
            cols = duckdb_index_columns(db_path)
        else:
            cols = postgres_index_columns(dsn, schema)
        assert cols == ["amount", "customer_id"], (
            "ix_amt on orders has columns " + repr(cols)
        )
    finally:
        if adapter == "postgres":
            drop_pg_schema(dsn, schema)