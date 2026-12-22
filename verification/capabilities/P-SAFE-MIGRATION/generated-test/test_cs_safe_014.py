# hotdocs-criterion: sha256:f3b398191766d0fad29b8d3162e4c6d1680554a43748517f1c88786b6dfcc8b9
"""CS-SAFE-014: adding a NOT NULL column without a default to a table with
rows is refused by plan (exit 1) and apply (exit 2) with "Cannot add" and
"item.qty" on stderr; with a default "0" the apply converges and the
existing row gets qty 0 (issue #42). Run for duckdb and postgres."""

import json
import os
import uuid

import pytest

import deploy_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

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
    "      - name: qty\n"
    "        type: integer\n"
    "        nullable: false\n"
)

QTY_WITH_DEFAULT = (
    "      - name: qty\n"
    "        type: integer\n"
    "        nullable: false\n"
    "        default: \"0\"\n"
)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_model(project_dir, text):
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    _write(os.path.join(models, "item.yml"), text)


def _run(capfd, verb, project_dir, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out, captured.err


class _DuckDBTarget:
    def __init__(self, project_dir):
        self.project_dir = project_dir
        self.path = os.path.join(project_dir, "dev.duckdb")
        self.schema = "main"

    def profile(self):
        return (
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + json.dumps(self.path) + "\n"
            "      schema: main\n"
        )

    def _query(self, sql, params=None):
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

    def execute(self, sql, params=None):
        import duckdb
        con = duckdb.connect(self.path)
        try:
            if params is None:
                con.execute(sql)
            else:
                con.execute(sql, params)
        finally:
            con.close()

    def query(self, sql, params=None):
        return self._query(sql, params)

    def item(self):
        return "main.item"

    def columns(self):
        rows = self.query(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = ? AND table_name = ?",
            ["main", "item"],
        )
        return [r[0].lower() for r in rows]

    def cleanup(self):
        pass


class _PostgresTarget:
    def __init__(self, project_dir, dsn):
        self.project_dir = project_dir
        self.dsn = dsn
        self.schema = "dmt_cs_safe_014_" + uuid.uuid4().hex[:12]

    def profile(self):
        return (
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + json.dumps(self.dsn) + "\n"
            "      schema: " + json.dumps(self.schema) + "\n"
        )

    def _connect(self):
        import psycopg
        return psycopg.connect(self.dsn, autocommit=True)

    def execute(self, sql, params=None):
        with self._connect() as con:
            con.execute(sql, params)

    def query(self, sql, params=None):
        with self._connect() as con:
            cur = con.execute(sql, params)
            return cur.fetchall()

    def item(self):
        return '"' + self.schema + '".item'

    def columns(self):
        rows = self.query(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s",
            [self.schema, "item"],
        )
        return [r[0].lower() for r in rows]

    def cleanup(self):
        try:
            self.execute('DROP SCHEMA IF EXISTS "' + self.schema + '" CASCADE')
        except Exception:
            pass


@pytest.fixture(params=["duckdb", "postgres"])
def target(request, tmp_path):
    project_dir = str(tmp_path)
    if request.param == "duckdb":
        pytest.importorskip("duckdb")
        t = _DuckDBTarget(project_dir)
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pytest.importorskip("psycopg")
        t = _PostgresTarget(project_dir, dsn)
    _write(os.path.join(project_dir, "dmt_project.yml"), PROJECT_YML)
    _write(os.path.join(project_dir, "profiles.yml"), t.profile())
    try:
        yield t
    finally:
        t.cleanup()


def _insert_row(target):
    if isinstance(target, _DuckDBTarget):
        target.execute("INSERT INTO " + target.item() + " (id, name) VALUES (1, 'a')")
    else:
        target.execute("INSERT INTO " + target.item() + " (id, name) VALUES (1, 'a')")


def test_cs_safe_014_add_not_null_column_without_default(target, capfd):
    project_dir = target.project_dir

    # Given: item applied, row (1, 'a') inserted
    _write_model(project_dir, BASE_MODEL)
    code, out, err = _run(capfd, "apply", project_dir)
    assert code == 0, "initial apply failed:\n" + out + "\n" + err
    _insert_row(target)

    # When: qty integer NOT NULL, no default
    _write_model(project_dir, BASE_MODEL + QTY_NO_DEFAULT)

    code, out, err = _run(capfd, "plan", project_dir)
    assert code == 1, "plan exit " + repr(code) + ":\n" + out + "\n" + err
    assert "Cannot add" in err, err
    assert "item.qty" in err, err

    code, out, err = _run(capfd, "apply", project_dir)
    assert code == 2, "apply exit " + repr(code) + ":\n" + out + "\n" + err
    assert "Cannot add" in err, err
    assert "item.qty" in err, err

    cols = target.columns()
    assert "id" in cols and "name" in cols, cols
    assert "qty" not in cols, cols

    # With the default "0", the apply converges
    _write_model(project_dir, BASE_MODEL + QTY_WITH_DEFAULT)
    code, out, err = _run(capfd, "apply", project_dir)
    assert code == 0, "apply with default exit " + repr(code) + ":\n" + out + "\n" + err
    assert "Converged" in (out + err), out + "\n" + err

    assert "qty" in target.columns()
    rows = target.query("SELECT qty FROM " + target.item() + " WHERE id = 1")
    assert len(rows) == 1, rows
    assert rows[0][0] == 0, rows