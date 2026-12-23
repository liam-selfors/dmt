# hotdocs-criterion: sha256:c70bfb28c171487cffe0efdf2328185b19b4d652e578270659e45d2a8482c954
"""CS-SAFE-011: adding and then removing an entity check converges on duckdb
and postgres, the checks in force follow the model, and existing rows survive."""

import os
import uuid

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_project(project_dir):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )


def _write_profiles(project_dir, adapter, pg_dsn, pg_schema):
    lines = ["shop:", "  target: dev", "  outputs:", "    dev:"]
    if adapter == "duckdb":
        lines.append("      type: duckdb")
        lines.append("      path: " + repr(os.path.join(project_dir, "dev.duckdb")))
        lines.append("      schema: main")
    else:
        lines.append("      type: postgres")
        lines.append("      dsn: " + repr(pg_dsn))
        lines.append("      schema: " + pg_schema)
    _write(os.path.join(project_dir, "profiles.yml"), "\n".join(lines) + "\n")


def _write_model(project_dir, checks):
    lines = [
        "version: 1",
        "entities:",
        "  - name: score",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: n",
        "        type: bigint",
        "    checks:",
    ]
    for name, expression in checks:
        lines.append("      - name: " + name)
        lines.append("        expression: " + repr(expression))
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    _write(os.path.join(models, "score.yml"), "\n".join(lines) + "\n")


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


class _Warehouse:
    def __init__(self, adapter, project_dir, pg_dsn, pg_schema):
        self.adapter = adapter
        self.project_dir = project_dir
        self.pg_dsn = pg_dsn
        self.pg_schema = pg_schema

    def _table(self):
        if self.adapter == "duckdb":
            return "main.score"
        return '"' + self.pg_schema + '".score'

    def insert(self, row):
        sql_text = "INSERT INTO " + self._table() + " (id, n) VALUES "
        if self.adapter == "duckdb":
            import duckdb

            con = duckdb.connect(os.path.join(self.project_dir, "dev.duckdb"))
            try:
                con.execute(sql_text + "(?, ?)", list(row))
                return True
            except duckdb.Error:
                return False
            finally:
                con.close()
        import psycopg

        with psycopg.connect(self.pg_dsn, autocommit=True) as con:
            try:
                con.execute(sql_text + "(%s, %s)", list(row))
                return True
            except psycopg.Error:
                return False

    def delete(self, row_id):
        sql_text = "DELETE FROM " + self._table() + " WHERE id = "
        if self.adapter == "duckdb":
            import duckdb

            con = duckdb.connect(os.path.join(self.project_dir, "dev.duckdb"))
            try:
                con.execute(sql_text + "?", [row_id])
            finally:
                con.close()
            return
        import psycopg

        with psycopg.connect(self.pg_dsn, autocommit=True) as con:
            con.execute(sql_text + "%s", [row_id])

    def rows(self):
        sql_text = "SELECT id, n FROM " + self._table() + " ORDER BY id"
        if self.adapter == "duckdb":
            import duckdb

            con = duckdb.connect(os.path.join(self.project_dir, "dev.duckdb"))
            try:
                return [tuple(r) for r in con.execute(sql_text).fetchall()]
            finally:
                con.close()
        import psycopg

        with psycopg.connect(self.pg_dsn, autocommit=True) as con:
            return [tuple(r) for r in con.execute(sql_text).fetchall()]


@pytest.fixture(params=["duckdb", "postgres"])
def setup(request, tmp_path):
    adapter = request.param
    pg_dsn = None
    pg_schema = None
    if adapter == "duckdb":
        pytest.importorskip("duckdb")
    else:
        pg_dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not pg_dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pytest.importorskip("psycopg")
        pg_schema = "dmt_cs_safe_011_" + uuid.uuid4().hex[:10]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _write_project(project_dir)
    _write_profiles(project_dir, adapter, pg_dsn, pg_schema)
    try:
        yield adapter, project_dir, _Warehouse(adapter, project_dir, pg_dsn, pg_schema)
    finally:
        if adapter == "postgres":
            import psycopg

            with psycopg.connect(pg_dsn, autocommit=True) as con:
                con.execute('DROP SCHEMA IF EXISTS "' + pg_schema + '" CASCADE')


def test_cs_safe_011_add_then_remove_check(setup, capfd):
    adapter, project_dir, wh = setup

    # Given: score with ck_a and ck_b, applied, row (1, 5) inserted.
    _write_model(project_dir, [("ck_a", "n >= 0"), ("ck_b", "n <= 100")])
    code, out = _run(capfd, project_dir, "apply")
    assert code == 0, out
    assert wh.insert((1, 5)), "inserting the given row (1, 5) failed"

    # When: ck_c is added, apply --allow-destructive, then plan.
    _write_model(
        project_dir,
        [("ck_a", "n >= 0"), ("ck_b", "n <= 100"), ("ck_c", "n <> 7")],
    )
    code, out = _run(capfd, project_dir, "apply", "--allow-destructive")
    assert code == 0, out
    assert "Converged" in out, out
    code, out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, out

    for row in [(2, 101), (2, 7)]:
        ok = wh.insert(row)
        if ok:
            wh.delete(row[0])
        assert not ok, "insert of %r succeeded after adding ck_c" % (row,)

    # Then ck_b is removed, apply --allow-destructive, then plan again.
    _write_model(project_dir, [("ck_a", "n >= 0"), ("ck_c", "n <> 7")])
    code, out = _run(capfd, project_dir, "apply", "--allow-destructive")
    assert code == 0, out
    assert "Converged" in out, out
    code, out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, out

    for row in [(2, 7), (2, -1)]:
        ok = wh.insert(row)
        if ok:
            wh.delete(row[0])
        assert not ok, "insert of %r succeeded after removing ck_b" % (row,)
    assert wh.insert((2, 101)), "insert of (2, 101) failed after removing ck_b"

    rows = wh.rows()
    assert (1, 5) in rows, rows