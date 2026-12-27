# hotdocs-criterion: sha256:d070de69ca0c9888e232cd6b0e2f4b6a647a6d9e577e4ece4e4142688a255593
"""CS-SAFE-006: changing an index's columns re-creates it (issue #14).

For each of a duckdb target and a postgres target: a project with entity
"orders" (id bigint primary key, amount integer, customer_id bigint) and
the index ix_amt on [amount] is applied; ix_amt is then changed to
[amount, customer_id] and applied again; "dmt plan --detailed-exitcode"
then exits 0, and the catalog shows ix_amt on orders over amount and
customer_id, in that order.
"""

import os
import uuid
from pathlib import Path

import pytest

import deploy_task


def write(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")


def model_text(index_columns):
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


def write_project(project_dir, output_lines):
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n" + "".join("      " + line + "\n" for line in output_lines),
    )
    write(os.path.join(project_dir, "models", "orders.yml"), model_text(["amount"]))


def run(capsys, project_dir, *args):
    argv = list(args) + ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def duckdb_index_columns(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT sql FROM duckdb_indexes() "
            "WHERE lower(index_name) = 'ix_amt' AND lower(table_name) = 'orders'"
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 1, "expected exactly one ix_amt on orders, got " + repr(rows)
    sql = rows[0][0]
    assert sql, "duckdb_indexes() shows no SQL for ix_amt"
    lower = sql.lower()
    on_pos = lower.find(" on ")
    open_pos = sql.find("(", on_pos if on_pos >= 0 else 0)
    close_pos = sql.rfind(")")
    assert open_pos >= 0 and close_pos > open_pos, "cannot parse index SQL " + repr(sql)
    inner = sql[open_pos + 1:close_pos]
    return [part.strip().strip('"').lower() for part in inner.split(",") if part.strip()]


def postgres_index_columns(dsn, schema):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as con:
        cur = con.execute(
            "SELECT count(*) FROM pg_index i "
            "JOIN pg_class c ON c.oid = i.indexrelid "
            "JOIN pg_class t ON t.oid = i.indrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "WHERE c.relname = 'ix_amt' AND t.relname = 'orders' AND n.nspname = %s",
            [schema],
        )
        count = cur.fetchone()[0]
        assert count == 1, "expected exactly one ix_amt on orders, got " + repr(count)
        cur = con.execute(
            "SELECT a.attname FROM pg_index i "
            "JOIN pg_class c ON c.oid = i.indexrelid "
            "JOIN pg_class t ON t.oid = i.indrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "CROSS JOIN LATERAL unnest(i.indkey::int2[]) WITH ORDINALITY AS k(attnum, ord) "
            "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum "
            "WHERE c.relname = 'ix_amt' AND t.relname = 'orders' AND n.nspname = %s "
            "ORDER BY k.ord",
            [schema],
        )
        return [row[0].lower() for row in cur.fetchall()]


def drop_postgres_schema(dsn, schema):
    try:
        import psycopg
    except ImportError:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_006_index_columns_change_recreates_index(adapter, tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    dsn = None
    schema = None

    if adapter == "duckdb":
        pytest.importorskip("duckdb")
        db_path = project_dir / "dev.duckdb"
        write_project(
            project_dir,
            [
                "type: duckdb",
                "path: " + repr(str(db_path)),
                "schema: main",
            ],
        )
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pytest.importorskip("psycopg")
        schema = "dmt_cs_safe_006_" + uuid.uuid4().hex[:12]
        write_project(
            project_dir,
            [
                "type: postgres",
                "dsn: " + repr(dsn),
                "schema: " + schema,
            ],
        )

    try:
        code, out = run(capsys, project_dir, "apply")
        assert code == 0, "first apply exited " + repr(code) + ":\n" + out

        write(project_dir / "models" / "orders.yml", model_text(["amount", "customer_id"]))

        code, out = run(capsys, project_dir, "apply")
        assert code == 0, "second apply exited " + repr(code) + ":\n" + out

        code, out = run(capsys, project_dir, "plan", "--detailed-exitcode")
        assert code == 0, "plan --detailed-exitcode exited " + repr(code) + ":\n" + out

        if adapter == "duckdb":
            columns = duckdb_index_columns(project_dir / "dev.duckdb")
        else:
            columns = postgres_index_columns(dsn, schema)
        assert columns == ["amount", "customer_id"], (
            "ix_amt on orders covers " + repr(columns)
        )
    finally:
        if adapter == "postgres" and dsn and schema:
            drop_postgres_schema(dsn, schema)