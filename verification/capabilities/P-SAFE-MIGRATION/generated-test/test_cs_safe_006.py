# hotdocs-criterion: sha256:03f1d857838efe8e28d0960f11c6a79a3f8ba07fac01256cbd0ac8ad01993ba0
"""CS-SAFE-006: changing an index's columns drops the old index before
creating the new one (issue #14), on duckdb and on postgres."""

import json
import os
import re
import uuid

import pytest

import deploy_task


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


def _write_project(project_dir, output_yaml_lines, model_text):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            + "".join("      " + line + "\n" for line in output_yaml_lines)
        )
    _write_model(project_dir, model_text)


def _write_model(project_dir, model_text):
    with open(os.path.join(project_dir, "models", "orders.yml"), "w") as f:
        f.write(model_text)


def _run(capsys, project_dir, *args):
    argv = list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    out = capsys.readouterr()
    return code, out.out + out.err


def _duckdb_index_columns(db_path):
    import duckdb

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
    cols = [c.strip().strip('"').lower() for c in m.group(1).split(",")]
    return cols


def _postgres_index_columns(dsn, schema):
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as con:
        cur = con.execute(
            "SELECT a.attname FROM pg_class i "
            "JOIN pg_index x ON x.indexrelid = i.oid "
            "JOIN pg_class t ON t.oid = x.indrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "CROSS JOIN LATERAL unnest(x.indkey::int2[]) WITH ORDINALITY AS k(attnum, ord) "
            "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum "
            "WHERE i.relname = 'ix_amt' AND t.relname = 'orders' AND n.nspname = %s "
            "ORDER BY k.ord",
            [schema],
        )
        return [r[0].lower() for r in cur.fetchall()]


def _drop_pg_schema(dsn, schema):
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as con:
        con.execute('DROP SCHEMA IF EXISTS "' + schema.replace('"', '""') + '" CASCADE')


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_006_index_columns_change(adapter, tmp_path, capsys):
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
        schema = "dmt_cs_safe_006_" + uuid.uuid4().hex[:12]
        output = [
            "type: postgres",
            "dsn: " + json.dumps(dsn),
            "schema: " + schema,
        ]

    try:
        _write_project(project_dir, output, MODEL_ONE)

        code1, out1 = _run(capsys, project_dir, "apply")
        assert code1 == 0, "first apply exited " + repr(code1) + ":\n" + out1

        _write_model(project_dir, MODEL_TWO)

        code2, out2 = _run(capsys, project_dir, "apply")
        assert code2 == 0, "second apply exited " + repr(code2) + ":\n" + out2

        code3, out3 = _run(capsys, project_dir, "plan", "--detailed-exitcode")
        assert code3 == 0, "plan exited " + repr(code3) + ":\n" + out3

        if adapter == "duckdb":
            cols = _duckdb_index_columns(db_path)
        else:
            cols = _postgres_index_columns(dsn, schema)
        assert cols == ["amount", "customer_id"], (
            "ix_amt columns in catalog: " + repr(cols)
        )
    finally:
        if adapter == "postgres" and dsn and schema:
            _drop_pg_schema(dsn, schema)