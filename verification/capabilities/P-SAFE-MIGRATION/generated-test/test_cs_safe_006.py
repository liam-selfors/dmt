# hotdocs-criterion: sha256:71a7c548f6f91de4eb5513a52d23a61ec745995e810f0eaa48b6333366e78344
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
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: amount\n"
    "        type: integer\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "    indexes:\n"
    "      - name: ix_amt\n"
    "        columns: [amount]\n"
)

MODEL_TWO = (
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
    "        columns: [amount, customer_id]\n"
)


def _yaml_str(value):
    # Single-quoted YAML scalar
    return "'" + str(value).replace("'", "''") + "'"


def _write_project(project_dir, output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            + "".join("      " + line + "\n" for line in output_lines)
        )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)


def _write_model(project_dir, text):
    with open(os.path.join(project_dir, "models", "orders.yml"), "w") as fh:
        fh.write(text)


def _run(capsys, project_dir, *args):
    argv = list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _clean_ident(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"`":
        text = text[1:-1]
    return text.lower()


def _duckdb_index_columns(db_path):
    import duckdb

    con = duckdb.connect(db_path)
    try:
        cur = con.execute(
            "SELECT index_name, table_name, sql, expressions FROM duckdb_indexes()"
        )
        rows = cur.fetchall()
    finally:
        con.close()
    matches = [
        r for r in rows
        if str(r[0]).lower() == "ix_amt" and str(r[1]).lower() == "orders"
    ]
    assert len(matches) == 1, "expected exactly one ix_amt on orders, got " + repr(rows)
    _, _, sql, expressions = matches[0]
    if sql:
        m = re.search(r"\(([^()]*)\)\s*;?\s*$", str(sql).strip())
        assert m, "cannot parse index sql " + repr(sql)
        return [_clean_ident(c) for c in m.group(1).split(",")]
    if isinstance(expressions, (list, tuple)):
        return [_clean_ident(str(c)) for c in expressions]
    text = str(expressions).strip().strip("[]")
    return [_clean_ident(c) for c in text.split(",")]


def _postgres_index_columns(dsn, schema):
    import psycopg

    sql = (
        "SELECT a.attname "
        "FROM pg_index i "
        "JOIN pg_class ic ON ic.oid = i.indexrelid "
        "JOIN pg_class t ON t.oid = i.indrelid "
        "JOIN pg_namespace n ON n.oid = t.relnamespace "
        "CROSS JOIN LATERAL unnest(i.indkey::int2[]) WITH ORDINALITY AS k(attnum, ord) "
        "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum "
        "WHERE n.nspname = %s AND lower(ic.relname) = 'ix_amt' "
        "AND lower(t.relname) = 'orders' "
        "ORDER BY k.ord"
    )
    with psycopg.connect(dsn, autocommit=True) as con:
        with con.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM pg_class ic "
                "JOIN pg_namespace n ON n.oid = ic.relnamespace "
                "WHERE n.nspname = %s AND lower(ic.relname) = 'ix_amt' "
                "AND ic.relkind = 'i'",
                (schema,),
            )
            count = cur.fetchone()[0]
            assert count == 1, "expected exactly one ix_amt index, found " + repr(count)
            cur.execute(sql, (schema,))
            return [str(r[0]).lower() for r in cur.fetchall()]


def _drop_pg_schema(dsn, schema):
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as con:
        with con.cursor() as cur:
            cur.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_006_index_column_change_drops_then_recreates(adapter, tmp_path, capsys):
    project_dir = str(tmp_path.resolve())
    dsn = None
    schema = "main"
    if adapter == "duckdb":
        db_path = os.path.join(project_dir, "dev.duckdb")
        output_lines = [
            "type: duckdb",
            "path: " + _yaml_str(db_path),
            "schema: main",
        ]
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        schema = "dmt_cs_safe_006_" + uuid.uuid4().hex[:12]
        output_lines = [
            "type: postgres",
            "dsn: " + _yaml_str(dsn),
            "schema: " + schema,
        ]

    _write_project(project_dir, output_lines)
    _write_model(project_dir, MODEL_ONE)

    try:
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
            "ix_amt columns in the catalog are " + repr(cols)
        )
    finally:
        if adapter == "postgres":
            _drop_pg_schema(dsn, schema)