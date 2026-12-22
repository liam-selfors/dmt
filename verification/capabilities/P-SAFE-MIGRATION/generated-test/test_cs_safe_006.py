# hotdocs-criterion: sha256:fe7bf4addc27c2be27ec72a9abcc106190280a3ab02e5f8aa8aa76d192fc64e0
"""CS-SAFE-006: changing an index's columns re-creates it (issue #14).

Given, for each of a duckdb target and a postgres target, a project with
entity "orders" (id bigint primary key, amount integer, customer_id bigint)
and the index ix_amt on [amount]; when "dmt apply" runs, then ix_amt is
changed to [amount, customer_id] and "dmt apply" runs again, then
"dmt plan --detailed-exitcode": both applies exit 0, the plan exits 0, and
the catalog shows ix_amt on orders over amount, customer_id in that order.
"""

import json
import os
import uuid

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_HEAD = (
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


def model_text(columns):
    return MODEL_HEAD + "        columns: [" + ", ".join(columns) + "]\n"


def write_project(project_dir, output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for key, value in output_lines:
        profiles += "      " + key + ": " + json.dumps(value) + "\n"
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(profiles)
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)


def write_model(project_dir, columns):
    with open(os.path.join(project_dir, "models", "orders.yml"), "w") as f:
        f.write(model_text(columns))


def run(verb_args, project_dir, capsys):
    argv = list(verb_args) + [
        "--project-dir",
        project_dir,
        "--profiles-dir",
        project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def duckdb_index_columns(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(db_path)
    try:
        rows = con.execute(
            "SELECT sql FROM duckdb_indexes() "
            "WHERE lower(index_name) = 'ix_amt' AND lower(table_name) = 'orders'"
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 1, "expected exactly one index ix_amt on orders, got " + repr(rows)
    sql = rows[0][0]
    assert sql, "duckdb_indexes() gave no sql for ix_amt"
    upper = sql.upper()
    on_pos = upper.find(" ON ")
    assert on_pos >= 0, "unexpected index sql: " + repr(sql)
    open_pos = sql.find("(", on_pos)
    close_pos = sql.rfind(")")
    assert 0 <= open_pos < close_pos, "unexpected index sql: " + repr(sql)
    inner = sql[open_pos + 1 : close_pos]
    return [part.strip().strip('"').lower() for part in inner.split(",")]


def postgres_index_columns(dsn, schema):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as con:
        count = con.execute(
            "SELECT count(*) FROM pg_index i "
            "JOIN pg_class ic ON ic.oid = i.indexrelid "
            "JOIN pg_class t ON t.oid = i.indrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "WHERE n.nspname = %s AND t.relname = 'orders' AND ic.relname = 'ix_amt'",
            [schema],
        ).fetchone()[0]
        assert count == 1, "expected exactly one index ix_amt on orders, got " + repr(count)
        rows = con.execute(
            "SELECT a.attname FROM pg_index i "
            "JOIN pg_class ic ON ic.oid = i.indexrelid "
            "JOIN pg_class t ON t.oid = i.indrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "CROSS JOIN LATERAL unnest(i.indkey::smallint[]) WITH ORDINALITY AS k(attnum, ord) "
            "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum "
            "WHERE n.nspname = %s AND t.relname = 'orders' AND ic.relname = 'ix_amt' "
            "ORDER BY k.ord",
            [schema],
        ).fetchall()
    return [r[0].lower() for r in rows]


def drop_postgres_schema(dsn, schema):
    try:
        import psycopg
    except ImportError:
        return
    with psycopg.connect(dsn, autocommit=True) as con:
        con.execute('DROP SCHEMA IF EXISTS "' + schema.replace('"', '""') + '" CASCADE')


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_006_changed_index_is_dropped_then_recreated(adapter, tmp_path, capsys):
    project_dir = str(tmp_path)
    schema = None
    dsn = None
    if adapter == "duckdb":
        pytest.importorskip("duckdb")
        db_path = os.path.join(project_dir, "dev.duckdb")
        write_project(
            project_dir,
            [("type", "duckdb"), ("path", db_path), ("schema", "main")],
        )
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pytest.importorskip("psycopg")
        schema = "dmt_cs_safe_006_" + uuid.uuid4().hex[:10]
        write_project(
            project_dir,
            [("type", "postgres"), ("dsn", dsn), ("schema", schema)],
        )

    try:
        write_model(project_dir, ["amount"])
        code, out = run(["apply"], project_dir, capsys)
        assert code == 0, "first apply exited " + repr(code) + ":\n" + out

        write_model(project_dir, ["amount", "customer_id"])
        code, out = run(["apply"], project_dir, capsys)
        assert code == 0, "second apply exited " + repr(code) + ":\n" + out

        code, out = run(["plan", "--detailed-exitcode"], project_dir, capsys)
        assert code == 0, "plan --detailed-exitcode exited " + repr(code) + ":\n" + out

        if adapter == "duckdb":
            columns = duckdb_index_columns(db_path)
        else:
            columns = postgres_index_columns(dsn, schema)
        assert columns == ["amount", "customer_id"], (
            "ix_amt covers " + repr(columns) + ", expected ['amount', 'customer_id']"
        )
    finally:
        if adapter == "postgres" and schema is not None:
            drop_postgres_schema(dsn, schema)