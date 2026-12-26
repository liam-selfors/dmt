# hotdocs-criterion: sha256:54a850b55a15e75d2f0d2fdd8638c296d16434e40e2ba9b692b577a6821e193e
import json
import os
import shutil
import tempfile
import uuid
from pathlib import Path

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


def q(value):
    # JSON strings are valid YAML double-quoted scalars.
    return json.dumps(value)


MODEL_BASE = (
    "version: 1\n"
    "entities:\n"
    "  - name: item\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: name\n"
    "        type: string\n"
)

MODEL_QTY_NO_DEFAULT = MODEL_BASE + (
    "      - name: qty\n"
    "        type: integer\n"
    "        nullable: false\n"
)

MODEL_QTY_DEFAULT = MODEL_BASE + (
    "      - name: qty\n"
    "        type: integer\n"
    "        nullable: false\n"
    "        default: \"0\"\n"
)


class DuckTarget:
    def __init__(self, project_dir):
        self.path = str(Path(project_dir) / "dev.duckdb")

    def output_yaml(self):
        return (
            "      type: duckdb\n"
            "      path: " + q(self.path) + "\n"
            "      schema: main\n"
        )

    def _connect(self):
        import duckdb
        return duckdb.connect(database=self.path)

    def execute(self, sql):
        con = self._connect()
        try:
            con.execute(sql)
        finally:
            con.close()

    def query(self, sql):
        con = self._connect()
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()

    def item(self):
        return "main.item"

    def item_columns(self):
        rows = self.query(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'main' AND table_name = 'item'"
        )
        return [str(r[0]).lower() for r in rows]

    def cleanup(self):
        pass


class PgTarget:
    def __init__(self, dsn):
        self.dsn = dsn
        self.schema = "dmt_cs_safe_014_" + uuid.uuid4().hex[:12]

    def output_yaml(self):
        return (
            "      type: postgres\n"
            "      dsn: " + q(self.dsn) + "\n"
            "      schema: " + q(self.schema) + "\n"
        )

    def _connect(self):
        import psycopg
        return psycopg.connect(self.dsn, autocommit=True)

    def execute(self, sql):
        con = self._connect()
        try:
            con.execute(sql)
        finally:
            con.close()

    def query(self, sql, params=None):
        con = self._connect()
        try:
            cur = con.execute(sql, params)
            return cur.fetchall()
        finally:
            con.close()

    def item(self):
        return '"' + self.schema + '".item'

    def item_columns(self):
        rows = self.query(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = 'item'",
            [self.schema],
        )
        return [str(r[0]).lower() for r in rows]

    def cleanup(self):
        try:
            self.execute('DROP SCHEMA IF EXISTS "' + self.schema + '" CASCADE')
        except Exception:
            pass


def find_refusals(obj):
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "refusals" and isinstance(v, list):
                found.append(v)
            else:
                found.extend(find_refusals(v))
    elif isinstance(obj, list):
        for v in obj:
            found.extend(find_refusals(v))
    return found


@pytest.fixture(params=["duckdb", "postgres"])
def setup(request):
    project_dir = tempfile.mkdtemp(prefix="cs_safe_014_")
    if request.param == "duckdb":
        target = DuckTarget(project_dir)
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            shutil.rmtree(project_dir, ignore_errors=True)
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        target = PgTarget(dsn)
    p = Path(project_dir)
    (p / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (p / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n" + target.output_yaml()
    )
    (p / "models").mkdir()
    (p / "models" / "item.yml").write_text(MODEL_BASE)
    try:
        yield project_dir, target
    finally:
        target.cleanup()
        shutil.rmtree(project_dir, ignore_errors=True)


def test_cs_safe_014_non_nullable_column_without_default_refused(setup, capfd):
    project_dir, target = setup

    def run(verb, *args):
        capfd.readouterr()
        rc = deploy_task.main(
            [verb] + list(args)
            + ["--project-dir", project_dir, "--profiles-dir", project_dir]
        )
        out = capfd.readouterr()
        return rc, out.out, out.err

    rc, out, err = run("apply")
    assert rc == 0, out + err

    target.execute("INSERT INTO " + target.item() + " (id, name) VALUES (1, 'a')")

    (Path(project_dir) / "models" / "item.yml").write_text(MODEL_QTY_NO_DEFAULT)

    # dmt plan
    rc, out, err = run("plan")
    assert rc == 2, out + err
    assert "error E501" in err, err
    assert "Cannot add" in err, err
    assert "item.qty" in err, err

    plan_path = Path(project_dir) / "target" / "plan.json"
    assert plan_path.is_file()
    plan_doc = json.loads(plan_path.read_text())
    lists = find_refusals(plan_doc)
    assert len(lists) >= 1, plan_doc
    refusals = [r for lst in lists for r in lst]
    assert len(refusals) == 1, refusals
    refusal = refusals[0]
    assert field(refusal, "code") == "E501", refusal
    assert field(refusal, "column") == "qty", refusal

    # dmt apply
    rc, out, err = run("apply")
    assert rc == 2, out + err
    assert "error E501" in err, err
    assert "Cannot add" in err, err
    assert "item.qty" in err, err

    assert "qty" not in target.item_columns()

    # with a default
    (Path(project_dir) / "models" / "item.yml").write_text(MODEL_QTY_DEFAULT)
    rc, out, err = run("apply")
    assert rc == 0, out + err
    assert "Converged" in (out + err), out + err

    assert "qty" in target.item_columns()
    rows = target.query("SELECT qty FROM " + target.item() + " WHERE id = 1")
    assert len(rows) == 1
    assert rows[0][0] == 0