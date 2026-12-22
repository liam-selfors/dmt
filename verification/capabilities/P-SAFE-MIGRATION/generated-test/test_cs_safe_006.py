# hotdocs-criterion: sha256:4b011d1afb601fe45a756a3d99a23900fdad099ec451546e7bc03dcd6f21f751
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


MODEL_TEMPLATE_HEAD = (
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
)


def write_model(project_dir, index_columns):
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    text = MODEL_TEMPLATE_HEAD + "        columns: [" + ", ".join(index_columns) + "]\n"
    with open(os.path.join(models, "orders.yml"), "w") as f:
        f.write(text)


def write_project(project_dir, output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    text = "shop:\n  target: dev\n  outputs:\n    dev:\n"
    for line in output_lines:
        text += "      " + line + "\n"
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(text)


def run(verb_args, project_dir, capsys):
    argv = list(verb_args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    capsys.readouterr()
    code = deploy_task.main(argv)
    out = capsys.readouterr()
    return code, out.out + out.err


def parse_index_sql_columns(sql):
    m = re.search(r"\((.*)\)\s*;?\s*$", sql.strip(), re.DOTALL)
    assert m is not None, "cannot parse index sql: " + repr(sql)
    cols = []
    for part in m.group(1).split(","):
        name = part.strip().strip('"').strip().lower()
        cols.append(name)
    return cols


def duckdb_index_columns(db_path):
    import duckdb

    con = duckdb.connect(db_path)
    try:
        rows = con.execute(
            "SELECT sql, expressions FROM duckdb_indexes() "
            "WHERE lower(index_name) = 'ix_amt' AND lower(table_name) = 'orders'"
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 1, "expected exactly one ix_amt on orders, got " + repr(rows)
    sql, expressions = rows[0]
    if sql:
        return parse_index_sql_columns(sql)
    if isinstance(expressions, str):
        expressions = [e for e in re.split(r"[\[\],']", expressions) if e.strip()]
    return [str(e).strip().strip('"').strip("'").lower() for e in expressions]


def postgres_index_columns(dsn, schema):
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as con:
        cur = con.execute(
            "SELECT count(*) FROM pg_index i "
            "JOIN pg_class ic ON ic.oid = i.indexrelid "
            "JOIN pg_class t ON t.oid = i.indrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "WHERE n.nspname = %s AND t.relname = 'orders' AND ic.relname = 'ix_amt'",
            (schema,),
        )
        assert cur.fetchone()[0] == 1, "expected exactly one ix_amt on orders"
        cur = con.execute(
            "SELECT a.attname FROM pg_index i "
            "JOIN pg_class ic ON ic.oid = i.indexrelid "
            "JOIN pg_class t ON t.oid = i.indrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "CROSS JOIN LATERAL unnest(i.indkey::int2[]) WITH ORDINALITY AS k(attnum, ord) "
            "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum "
            "WHERE n.nspname = %s AND t.relname = 'orders' AND ic.relname = 'ix_amt' "
            "ORDER BY k.ord",
            (schema,),
        )
        return [r[0] for r in cur.fetchall()]


def drop_postgres_schema(dsn, schema):
    try:
        import psycopg

        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute('DROP SCHEMA IF EXISTS "' + schema.replace('"', '""') + '" CASCADE')
    except Exception:
        pass


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_006_index_columns_change_drops_then_creates(adapter, tmp_path, capsys):
    project_dir = str(tmp_path.resolve())
    dsn = None
    schema = None
    if adapter == "duckdb":
        db_path = os.path.join(project_dir, "dev.duckdb")
        output = [
            "type: duckdb",
            "path: " + json.dumps(db_path),
            "schema: main",
        ]
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        try:
            import psycopg  # noqa: F401
        except ImportError:
            pytest.skip("psycopg is not installed")
        schema = "dmt_cs_safe_006_" + uuid.uuid4().hex[:12]
        output = [
            "type: postgres",
            "dsn: " + json.dumps(dsn),
            "schema: " + schema,
        ]

    write_project(project_dir, output)
    write_model(project_dir, ["amount"])

    try:
        code1, out1 = run(["apply"], project_dir, capsys)
        assert code1 == 0, "first apply exited " + repr(code1) + ":\n" + out1

        write_model(project_dir, ["amount", "customer_id"])

        code2, out2 = run(["apply"], project_dir, capsys)
        assert code2 == 0, "second apply exited " + repr(code2) + ":\n" + out2

        code3, out3 = run(["plan", "--detailed-exitcode"], project_dir, capsys)
        assert code3 == 0, "plan --detailed-exitcode exited " + repr(code3) + ":\n" + out3

        if adapter == "duckdb":
            cols = duckdb_index_columns(db_path)
        else:
            cols = postgres_index_columns(dsn, schema)
        assert [c.lower() for c in cols] == ["amount", "customer_id"], (
            "ix_amt columns in catalog: " + repr(cols)
        )
    finally:
        if adapter == "postgres" and schema is not None:
            drop_postgres_schema(dsn, schema)