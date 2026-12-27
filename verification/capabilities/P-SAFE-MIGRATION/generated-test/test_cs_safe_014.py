# hotdocs-criterion: sha256:f896c8a54d640db521fe3d236901c9ebb2e0f2b47c1efa0fc121eced07a2d0c4
"""CS-SAFE-014: adding a NOT NULL column without a default to a populated
table is refused with E501 by both plan and apply; with a default it applies.
"""

import json
import os
import uuid
from pathlib import Path

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


BASE_MODEL = (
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

QTY_NO_DEFAULT = (
    BASE_MODEL
    + "      - name: qty\n"
    + "        type: integer\n"
    + "        nullable: false\n"
)

QTY_WITH_DEFAULT = (
    BASE_MODEL
    + "      - name: qty\n"
    + "        type: integer\n"
    + "        nullable: false\n"
    + "        default: 0\n"
)


class Target:
    def __init__(self, adapter, project_dir):
        self.adapter = adapter
        self.project_dir = project_dir
        self.dsn = None
        self.schema = None
        if adapter == "duckdb":
            self.path = str(Path(project_dir).resolve() / "dev.duckdb")
            self.schema = "main"
        else:
            self.dsn = os.environ["DMT_TEST_POSTGRES_DSN"]
            self.schema = "dmt_cs_safe_014_" + uuid.uuid4().hex[:12]

    def profile_output(self):
        if self.adapter == "duckdb":
            return (
                "      type: duckdb\n"
                + "      path: " + repr(self.path) + "\n"
                + "      schema: main\n"
            )
        return (
            "      type: postgres\n"
            + "      dsn: " + repr(self.dsn) + "\n"
            + "      schema: " + repr(self.schema) + "\n"
        )

    def _connect(self):
        if self.adapter == "duckdb":
            import duckdb

            return duckdb.connect(self.path)
        import psycopg

        return psycopg.connect(self.dsn, autocommit=True)

    def execute(self, sql, params=None):
        conn = self._connect()
        try:
            if self.adapter == "duckdb":
                conn.execute(sql, params or [])
            else:
                with conn.cursor() as cur:
                    cur.execute(sql, params)
        finally:
            conn.close()

    def query(self, sql, params=None):
        conn = self._connect()
        try:
            if self.adapter == "duckdb":
                return conn.execute(sql, params or []).fetchall()
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchall()
        finally:
            conn.close()

    def table_sql(self):
        if self.adapter == "duckdb":
            return "main.item"
        return '"' + self.schema + '".item'

    def param(self):
        return "?" if self.adapter == "duckdb" else "%s"

    def has_column(self, column):
        p = self.param()
        rows = self.query(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = " + p + " AND table_name = " + p
            + " AND column_name = " + p,
            [self.schema, "item", column],
        )
        return len(rows) > 0

    def cleanup(self):
        if self.adapter == "postgres":
            try:
                self.execute('DROP SCHEMA IF EXISTS "' + self.schema + '" CASCADE')
            except Exception:
                pass


def write_project(project_dir, target):
    d = Path(project_dir)
    (d / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (d / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + target.profile_output()
    )
    (d / "models").mkdir(exist_ok=True)
    write_model(project_dir, BASE_MODEL)


def write_model(project_dir, text):
    (Path(project_dir) / "models" / "item.yml").write_text(text)


def run(capfd, project_dir, *args):
    capfd.readouterr()
    argv = list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    out = capfd.readouterr()
    return code, out.out, out.err


def find_refusals(value):
    if isinstance(value, dict):
        if "refusals" in value and isinstance(value["refusals"], list):
            return value["refusals"]
        for v in value.values():
            found = find_refusals(v)
            if found is not None:
                return found
    elif isinstance(value, list):
        for v in value:
            found = find_refusals(v)
            if found is not None:
                return found
    return None


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_014_not_null_column_without_default_refused(adapter, tmp_path, capfd):
    if adapter == "duckdb":
        pytest.importorskip("duckdb")
    else:
        if not os.environ.get("DMT_TEST_POSTGRES_DSN"):
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pytest.importorskip("psycopg")

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    target = Target(adapter, project_dir)
    try:
        write_project(project_dir, target)

        code, out, err = run(capfd, project_dir, "apply")
        assert code == 0, "initial apply failed:\n" + out + "\n" + err

        p = target.param()
        target.execute(
            "INSERT INTO " + target.table_sql() + " (id, name) VALUES (" + p + ", " + p + ")",
            [1, "a"],
        )

        write_model(project_dir, QTY_NO_DEFAULT)

        plan_json = project_dir / "target" / "plan.json"
        if plan_json.exists():
            plan_json.unlink()

        code, out, err = run(capfd, project_dir, "plan")
        assert code == 2, "plan exit " + repr(code) + ":\n" + out + "\n" + err
        assert "error E501" in err, err
        assert "Cannot add" in err, err
        assert "item.qty" in err, err

        assert plan_json.is_file(), "target/plan.json was not written"
        data = json.loads(plan_json.read_text())
        refusals = find_refusals(data)
        assert refusals is not None, "plan.json has no refusals: " + json.dumps(data)[:2000]
        assert len(refusals) == 1, refusals
        assert field(refusals[0], "code") == "E501", refusals
        assert field(refusals[0], "column") == "qty", refusals

        code, out, err = run(capfd, project_dir, "apply")
        assert code == 2, "apply exit " + repr(code) + ":\n" + out + "\n" + err
        assert "error E501" in err, err
        assert "Cannot add" in err, err
        assert "item.qty" in err, err

        assert not target.has_column("qty")

        write_model(project_dir, QTY_WITH_DEFAULT)
        code, out, err = run(capfd, project_dir, "apply")
        assert code == 0, "apply with default exit " + repr(code) + ":\n" + out + "\n" + err
        assert "Converged" in out + err, out + "\n" + err

        assert target.has_column("qty")
        rows = target.query(
            "SELECT qty FROM " + target.table_sql() + " WHERE id = " + p, [1]
        )
        assert len(rows) == 1
        assert rows[0][0] == 0
    finally:
        target.cleanup()