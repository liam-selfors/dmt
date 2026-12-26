# hotdocs-criterion: sha256:928cf7f01601b5be6840f5603dc5d6a4443ff42703e5f39d2e28ec646871543a
"""CS-SAFE-011: adding and removing named entity checks converges on duckdb
and postgres, keeps existing rows, and the warehouse enforces exactly the
checks of the model after each apply."""

import json
import os
import uuid

import pytest

import catalog_introspector  # noqa: F401
import conformance_task  # noqa: F401
import connectors  # noqa: F401
import dependency_graph  # noqa: F401
import deploy_executor  # noqa: F401
import deploy_task
import dialect_bigquery  # noqa: F401
import dialect_databricks  # noqa: F401
import dialect_duckdb  # noqa: F401
import dialect_oracle  # noqa: F401
import dialect_postgres  # noqa: F401
import dialect_redshift  # noqa: F401
import dialect_snowflake  # noqa: F401
import dialect_tsql  # noqa: F401
import diff_engine  # noqa: F401
import migration_planner  # noqa: F401
import type_system  # noqa: F401


def q(value):
    """A YAML double-quoted scalar (JSON strings are valid YAML)."""
    return json.dumps(value)


def write_project(project_dir, output_lines, checks):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    profiles = "shop:\n  target: dev\n  outputs:\n    dev:\n"
    for key, value in output_lines:
        profiles += "      " + key + ": " + q(value) + "\n"
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: score\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: n\n"
        "        type: bigint\n"
        "    checks:\n"
    )
    for name, expression in checks:
        text += "      - name: " + q(name) + "\n"
        text += "        expression: " + q(expression) + "\n"
    with open(os.path.join(models, "score.yml"), "w") as fh:
        fh.write(text)


def run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


class DuckDBTarget:
    def __init__(self, project_dir):
        import duckdb  # noqa: F401
        self.path = os.path.join(os.path.abspath(project_dir), "dev.duckdb")
        self.output = [("type", "duckdb"), ("path", self.path), ("schema", "main")]
        self.table = "main.score"

    def execute(self, sql, params=None):
        import duckdb
        con = duckdb.connect(self.path)
        try:
            if params is None:
                con.execute(sql)
            else:
                con.execute(sql, params)
            try:
                return con.fetchall()
            except Exception:
                return []
        finally:
            con.close()

    def cleanup(self):
        pass


class PostgresTarget:
    def __init__(self, project_dir):
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pytest.importorskip("psycopg")
        self.dsn = dsn
        self.schema = "dmt_cs_safe_011_" + uuid.uuid4().hex[:12]
        self.output = [("type", "postgres"), ("dsn", dsn), ("schema", self.schema)]
        self.table = '"' + self.schema + '".score'

    def execute(self, sql, params=None):
        import psycopg
        with psycopg.connect(self.dsn, autocommit=True) as con:
            cur = con.execute(sql.replace("?", "%s"), params)
            if cur.description is None:
                return []
            return cur.fetchall()

    def cleanup(self):
        try:
            self.execute('DROP SCHEMA IF EXISTS "' + self.schema + '" CASCADE')
        except Exception:
            pass


def insert(target, id_value, n_value):
    target.execute(
        "INSERT INTO " + target.table + " (id, n) VALUES (?, ?)",
        [id_value, n_value],
    )


def insert_fails(target, id_value, n_value):
    try:
        insert(target, id_value, n_value)
    except Exception:
        return True
    return False


def rows(target):
    return sorted(
        tuple(int(v) for v in r)
        for r in target.execute("SELECT id, n FROM " + target.table)
    )


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_011_add_and_remove_named_checks(adapter, tmp_path, capfd):
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    if adapter == "duckdb":
        target = DuckDBTarget(project_dir)
    else:
        target = PostgresTarget(project_dir)
    try:
        ck_a = ("ck_a", "n >= 0")
        ck_b = ("ck_b", "n <= 100")
        ck_c = ("ck_c", "n <> 7")

        # Given: the project with ck_a and ck_b, applied, and row (1, 5).
        write_project(project_dir, target.output, [ck_a, ck_b])
        code, output = run(capfd, project_dir, "apply")
        assert code == 0, output
        insert(target, 1, 5)
        assert rows(target) == [(1, 5)]

        # When: ck_c is added, apply --allow-destructive, then plan.
        write_project(project_dir, target.output, [ck_a, ck_b, ck_c])
        code, output = run(capfd, project_dir, "apply", "--allow-destructive")
        assert code == 0, output
        assert "Converged" in output, output
        code, output = run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert code == 0, output

        assert insert_fails(target, 2, 101), "(2, 101) was accepted although ck_b exists"
        assert insert_fails(target, 2, 7), "(2, 7) was accepted although ck_c exists"
        assert rows(target) == [(1, 5)]

        # Then ck_b is removed, apply --allow-destructive, then plan.
        write_project(project_dir, target.output, [ck_a, ck_c])
        code, output = run(capfd, project_dir, "apply", "--allow-destructive")
        assert code == 0, output
        assert "Converged" in output, output
        code, output = run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert code == 0, output

        assert insert_fails(target, 2, 7), "(2, 7) was accepted although ck_c exists"
        assert insert_fails(target, 2, -1), "(2, -1) was accepted although ck_a exists"
        insert(target, 2, 101)

        assert (1, 5) in rows(target)
        assert rows(target) == [(1, 5), (2, 101)]
    finally:
        target.cleanup()