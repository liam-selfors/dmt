# hotdocs-criterion: sha256:d81207aa17c5e63ca0dafd9ba752b9fdb009b6cda0cf6f79cbe5135bb290a59d
"""CS-SAFE-011: adding a check, then removing another, converges on duckdb
and postgres and keeps existing rows; the checks in force are exactly the
model's after each apply."""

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _q(value):
    # A JSON string is a valid YAML flow scalar.
    return json.dumps(value)


def _write_project(project_dir, output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write("shop:\n  target: dev\n  outputs:\n    dev:\n")
        for line in output_lines:
            fh.write("      " + line + "\n")
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)


def _write_model(project_dir, checks):
    lines = [
        "version: 1",
        "entities:",
        "  - name: score",
        "    columns:",
        "      - {name: id, type: bigint, primary_key: true}",
        "      - {name: n, type: bigint}",
        "    checks:",
    ]
    for name, expression in checks:
        lines.append("      - {name: " + name + ", expression: " + _q(expression) + "}")
    with open(os.path.join(project_dir, "models", "score.yml"), "w") as fh:
        fh.write("\n".join(lines) + "\n")


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


class _DuckDB:
    def __init__(self, path):
        import duckdb

        self.duckdb = duckdb
        self.path = path

    def try_execute(self, sql):
        con = self.duckdb.connect(self.path)
        try:
            con.execute(sql)
            return True
        except self.duckdb.Error:
            return False
        finally:
            con.close()

    def rows(self, sql):
        con = self.duckdb.connect(self.path)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()

    def table(self):
        return "main.score"

    def cleanup(self):
        pass


class _Postgres:
    def __init__(self, dsn, schema):
        import psycopg

        self.psycopg = psycopg
        self.dsn = dsn
        self.schema = schema

    def try_execute(self, sql):
        con = self.psycopg.connect(self.dsn, autocommit=True)
        try:
            con.execute(sql)
            return True
        except self.psycopg.Error:
            return False
        finally:
            con.close()

    def rows(self, sql):
        con = self.psycopg.connect(self.dsn, autocommit=True)
        try:
            return [tuple(r) for r in con.execute(sql).fetchall()]
        finally:
            con.close()

    def table(self):
        return '"' + self.schema + '".score'

    def cleanup(self):
        con = self.psycopg.connect(self.dsn, autocommit=True)
        try:
            con.execute('DROP SCHEMA IF EXISTS "' + self.schema + '" CASCADE')
        finally:
            con.close()


@pytest.fixture(params=["duckdb", "postgres"])
def target(request, tmp_path):
    project_dir = str(tmp_path.resolve())
    if request.param == "duckdb":
        pytest.importorskip("duckdb")
        db_path = os.path.join(project_dir, "dev.duckdb")
        _write_project(
            project_dir,
            ["type: duckdb", "path: " + _q(db_path), "schema: main"],
        )
        db = _DuckDB(db_path)
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pytest.importorskip("psycopg")
        schema = "dmt_cs_safe_011_" + uuid.uuid4().hex[:12]
        _write_project(
            project_dir,
            ["type: postgres", "dsn: " + _q(dsn), "schema: " + _q(schema)],
        )
        db = _Postgres(dsn, schema)
    try:
        yield project_dir, db
    finally:
        db.cleanup()


def test_cs_safe_011_add_and_remove_checks(target, capfd):
    project_dir, db = target

    # Given: score with ck_a and ck_b, applied, and the row (1, 5).
    _write_model(project_dir, [("ck_a", "n >= 0"), ("ck_b", "n <= 100")])
    code, out = _run(capfd, project_dir, "apply")
    assert code == 0, out
    assert db.try_execute("INSERT INTO " + db.table() + " VALUES (1, 5)")

    # When: ck_c is added.
    _write_model(
        project_dir,
        [("ck_a", "n >= 0"), ("ck_b", "n <= 100"), ("ck_c", "n <> 7")],
    )
    code, out = _run(capfd, project_dir, "apply", "--allow-destructive")
    assert code == 0, out
    assert "Converged" in out, out

    code, out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, out

    assert not db.try_execute("INSERT INTO " + db.table() + " VALUES (2, 101)")
    assert not db.try_execute("INSERT INTO " + db.table() + " VALUES (2, 7)")
    assert db.rows("SELECT id, n FROM " + db.table() + " ORDER BY id") == [(1, 5)]

    # Then ck_b is removed.
    _write_model(project_dir, [("ck_a", "n >= 0"), ("ck_c", "n <> 7")])
    code, out = _run(capfd, project_dir, "apply", "--allow-destructive")
    assert code == 0, out
    assert "Converged" in out, out

    code, out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, out

    assert not db.try_execute("INSERT INTO " + db.table() + " VALUES (2, 7)")
    assert not db.try_execute("INSERT INTO " + db.table() + " VALUES (2, -1)")
    assert db.try_execute("INSERT INTO " + db.table() + " VALUES (2, 101)")

    rows = db.rows("SELECT id, n FROM " + db.table() + " ORDER BY id")
    assert (1, 5) in rows, rows
    assert rows == [(1, 5), (2, 101)], rows