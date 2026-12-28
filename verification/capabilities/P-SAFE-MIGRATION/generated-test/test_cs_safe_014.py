# hotdocs-criterion: sha256:7148534f5619db6b3432b8fa0d3a148c377210cb2d603f66c8a050f6ad9ce58c
import json
import os
import uuid
from pathlib import Path

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROJECT_YML = "name: shop\nconfig-version: 1\n"


def model_text(qty_mode):
    text = (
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
    if qty_mode in ("no_default", "default"):
        text += (
            "      - name: qty\n"
            "        type: integer\n"
            "        nullable: false\n"
        )
        if qty_mode == "default":
            text += "        default: 0\n"
    return text


def write_model(project, qty_mode):
    models = project / "models"
    models.mkdir(exist_ok=True)
    (models / "item.yml").write_text(model_text(qty_mode))


class Backend:
    def __init__(self, kind, project):
        self.kind = kind
        self.project = project
        self.schema = None
        self.dsn = None
        if kind == "duckdb":
            self.duckdb = pytest.importorskip("duckdb")
            self.db_path = str(project / "dev.duckdb")
            self.schema = "main"
            output = (
                "      type: duckdb\n"
                "      path: " + repr(self.db_path) + "\n"
                "      schema: main\n"
            )
        else:
            self.dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
            if not self.dsn:
                pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
            self.psycopg = pytest.importorskip("psycopg")
            self.schema = "dmt_safe014_" + uuid.uuid4().hex[:12]
            output = (
                "      type: postgres\n"
                "      dsn: " + repr(self.dsn) + "\n"
                "      schema: " + repr(self.schema) + "\n"
            )
        profiles = (
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n" + output.replace("      ", "      ", 1)
        )
        (project / "profiles.yml").write_text(profiles)

    def _run(self, sql, params=None, fetch=False):
        if self.kind == "duckdb":
            con = self.duckdb.connect(self.db_path)
            try:
                if params is None:
                    con.execute(sql)
                else:
                    con.execute(sql, params)
                return con.fetchall() if fetch else None
            finally:
                con.close()
        con = self.psycopg.connect(self.dsn, autocommit=True)
        try:
            with con.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchall() if fetch else None
        finally:
            con.close()

    def table(self):
        return '"' + self.schema + '".item'

    def insert_row(self):
        self._run("INSERT INTO " + self.table() + " (id, name) VALUES (1, 'a')")

    def columns(self):
        if self.kind == "duckdb":
            rows = self._run(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = ? AND table_name = 'item'",
                [self.schema],
                fetch=True,
            )
        else:
            rows = self._run(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = %s AND table_name = 'item'",
                [self.schema],
                fetch=True,
            )
        return [str(r[0]).lower() for r in rows]

    def qty_of_row_1(self):
        rows = self._run("SELECT qty FROM " + self.table() + " WHERE id = 1", fetch=True)
        return rows

    def cleanup(self):
        if self.kind == "postgres" and self.schema:
            try:
                self._run('DROP SCHEMA IF EXISTS "' + self.schema + '" CASCADE')
            except Exception:
                pass


def run(capsys, verb, project, *extra):
    capsys.readouterr()
    code = deploy_task.main(
        [verb, *extra, "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.mark.parametrize("kind", ["duckdb", "postgres"])
def test_cs_safe_014_not_null_column_without_default_is_refused(kind, tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    backend = Backend(kind, project)
    try:
        write_model(project, "none")
        code, out, err = run(capsys, "apply", project)
        assert code == 0, out + err
        backend.insert_row()

        # Add qty integer NOT NULL without a default.
        write_model(project, "no_default")

        plan_json = project / "target" / "plan.json"
        if plan_json.exists():
            plan_json.unlink()

        code, out, err = run(capsys, "plan", project)
        assert code == 2, out + err
        assert "error E501" in err, err
        assert "Cannot add" in err, err
        assert "item.qty" in err, err

        assert plan_json.is_file(), "target/plan.json was not written"
        data = json.loads(plan_json.read_text())
        refusals = data["refusals"]
        assert len(refusals) == 1, refusals
        assert field(refusals[0], "code") == "E501"
        assert field(refusals[0], "column") == "qty"

        code, out, err = run(capsys, "apply", project)
        assert code == 2, out + err
        assert "error E501" in err, err
        assert "Cannot add" in err, err
        assert "item.qty" in err, err

        assert "qty" not in backend.columns()

        # With a default of 0 the column can be added.
        write_model(project, "default")
        code, out, err = run(capsys, "apply", project)
        assert code == 0, out + err
        assert "Converged" in out + err, out + err

        assert "qty" in backend.columns()
        rows = backend.qty_of_row_1()
        assert len(rows) == 1, rows
        assert rows[0][0] == 0
    finally:
        backend.cleanup()