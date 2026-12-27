# hotdocs-criterion: sha256:83a3b916b97b9c50a00550cbf1456eeb553acc8ae59c185bacf64dda3448f93b
"""CS-SAFE-011: adding and removing entity checks converges on duckdb and postgres.

Given, for each of a duckdb target and a postgres target, a project with the
entity "score" (id bigint primary key, n bigint) and the entity checks
ck_a "n >= 0" and ck_b "n <= 100", applied, and the row (1, 5) inserted;
when ck_c "n <> 7" is added and "dmt apply --allow-destructive" then
"dmt plan --detailed-exitcode" run, then ck_b is removed and both run again;
then both applies exit 0 with "Converged", both plans exit 0, after the first
(2, 101) and (2, 7) are rejected, after the second (2, 7) and (2, -1) are
rejected and (2, 101) is accepted, and the row (1, 5) is still there.
"""

import os
import uuid
from pathlib import Path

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------- project files


def write_project(project_dir, output_lines):
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "".join("      " + line + "\n" for line in output_lines)
    )
    (project_dir / "profiles.yml").write_text(profiles)


def write_model(project_dir, checks):
    text = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: score\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: n\n"
        + "        type: bigint\n"
        + "    checks:\n"
    )
    for name, expression in checks:
        text += (
            "      - name: " + repr(name) + "\n"
            + "        expression: " + repr(expression) + "\n"
        )
    (Path(project_dir) / "models" / "score.yml").write_text(text)


# ---------------------------------------------------------------- running dmt


def run_dmt(capfd, project_dir, *args):
    capfd.readouterr()
    argv = [
        *args,
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


# ---------------------------------------------------------------- warehouse access


class DuckDBTarget:
    def __init__(self, project_dir):
        self.duckdb = pytest.importorskip("duckdb")
        self.path = str(Path(project_dir) / "dev.duckdb")
        self.relation = "main.score"

    def output_lines(self):
        return [
            "type: duckdb",
            "path: " + repr(self.path),
            "schema: main",
        ]

    def execute(self, sql, params=None):
        con = self.duckdb.connect(database=self.path)
        try:
            if params is None:
                con.execute(sql)
            else:
                con.execute(sql, params)
            try:
                return con.fetchall()
            except Exception:
                return None
        finally:
            con.close()

    def cleanup(self):
        pass


class PostgresTarget:
    def __init__(self, project_dir):
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        self.psycopg = pytest.importorskip("psycopg")
        self.dsn = dsn
        self.schema = "dmt_cs_safe_011_" + uuid.uuid4().hex[:12]
        self.relation = '"' + self.schema + '".score'

    def output_lines(self):
        return [
            "type: postgres",
            "dsn: " + repr(self.dsn),
            "schema: " + repr(self.schema),
        ]

    def execute(self, sql, params=None):
        con = self.psycopg.connect(self.dsn, autocommit=True)
        try:
            cur = con.cursor()
            if params is None:
                cur.execute(sql)
            else:
                cur.execute(sql.replace("?", "%s"), params)
            if cur.description is None:
                return None
            return cur.fetchall()
        finally:
            con.close()

    def cleanup(self):
        try:
            self.execute('DROP SCHEMA IF EXISTS "' + self.schema + '" CASCADE')
        except Exception:
            pass


def insert(target, row_id, n):
    target.execute(
        "INSERT INTO " + target.relation + " (id, n) VALUES (?, ?)", [row_id, n]
    )


def insert_fails(target, row_id, n):
    try:
        insert(target, row_id, n)
    except Exception:
        return True
    return False


def row_one(target):
    rows = target.execute(
        "SELECT id, n FROM " + target.relation + " WHERE id = 1"
    )
    return [tuple(int(v) for v in r) for r in rows]


# ---------------------------------------------------------------- the scenario


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_011_add_and_remove_checks(adapter, tmp_path, capfd):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    target = DuckDBTarget(project_dir) if adapter == "duckdb" else PostgresTarget(project_dir)
    try:
        write_project(project_dir, target.output_lines())
        write_model(project_dir, [("ck_a", "n >= 0"), ("ck_b", "n <= 100")])

        # Given: applied, and the row (1, 5) inserted.
        code, out = run_dmt(capfd, project_dir, "apply")
        assert code == 0, out
        insert(target, 1, 5)
        assert row_one(target) == [(1, 5)]

        # When: ck_c is added.
        write_model(
            project_dir,
            [("ck_a", "n >= 0"), ("ck_b", "n <= 100"), ("ck_c", "n <> 7")],
        )
        code, out = run_dmt(capfd, project_dir, "apply", "--allow-destructive")
        assert code == 0, out
        assert "Converged" in out, out

        code, out = run_dmt(capfd, project_dir, "plan", "--detailed-exitcode")
        assert code == 0, out

        assert insert_fails(target, 2, 101), "(2, 101) was accepted although ck_b holds"
        assert insert_fails(target, 2, 7), "(2, 7) was accepted although ck_c holds"
        assert row_one(target) == [(1, 5)]

        # Then: ck_b is removed.
        write_model(project_dir, [("ck_a", "n >= 0"), ("ck_c", "n <> 7")])
        code, out = run_dmt(capfd, project_dir, "apply", "--allow-destructive")
        assert code == 0, out
        assert "Converged" in out, out

        code, out = run_dmt(capfd, project_dir, "plan", "--detailed-exitcode")
        assert code == 0, out

        assert insert_fails(target, 2, 7), "(2, 7) was accepted although ck_c holds"
        assert insert_fails(target, 2, -1), "(2, -1) was accepted although ck_a holds"
        assert not insert_fails(target, 2, 101), "(2, 101) was rejected after ck_b was removed"

        assert row_one(target) == [(1, 5)]
    finally:
        target.cleanup()