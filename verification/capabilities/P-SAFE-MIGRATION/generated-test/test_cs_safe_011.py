# hotdocs-criterion: sha256:83721cbc17876c6dfe5cc4a96755ca552c6b91e4220331a73716d6ebde6c83ef
import os
import uuid

import pytest

import deploy_task


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_project(project_dir, adapter, pg_schema):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    if adapter == "duckdb":
        output = (
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(os.path.join(project_dir, "dev.duckdb")) + "\n"
            "      schema: main\n"
        )
    else:
        output = (
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + repr(os.environ["DMT_TEST_POSTGRES_DSN"]) + "\n"
            "      schema: " + repr(pg_schema) + "\n"
        )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n  target: dev\n  outputs:\n" + output,
    )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)


def _write_model(project_dir, checks):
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
        text += (
            "      - name: " + repr(name) + "\n"
            "        expression: " + repr(expression) + "\n"
        )
    _write(os.path.join(project_dir, "models", "score.yml"), text)


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


class _Db:
    def __init__(self, adapter, project_dir, pg_schema):
        self.adapter = adapter
        self.project_dir = project_dir
        self.pg_schema = pg_schema

    def _connect(self):
        if self.adapter == "duckdb":
            import duckdb

            return duckdb.connect(os.path.join(self.project_dir, "dev.duckdb"))
        import psycopg

        return psycopg.connect(os.environ["DMT_TEST_POSTGRES_DSN"], autocommit=True)

    def table(self):
        if self.adapter == "duckdb":
            return "main.score"
        return '"' + self.pg_schema + '".score'

    def insert(self, row_id, n):
        conn = self._connect()
        try:
            sql = "INSERT INTO " + self.table() + " (id, n) VALUES (" + str(int(row_id)) + ", " + str(int(n)) + ")"
            if self.adapter == "duckdb":
                conn.execute(sql)
            else:
                with conn.cursor() as cur:
                    cur.execute(sql)
        finally:
            conn.close()

    def try_insert(self, row_id, n):
        try:
            self.insert(row_id, n)
        except Exception:
            return False
        return True

    def rows(self):
        conn = self._connect()
        try:
            sql = "SELECT id, n FROM " + self.table() + " ORDER BY id"
            if self.adapter == "duckdb":
                result = conn.execute(sql).fetchall()
            else:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    result = cur.fetchall()
            return [(int(a), int(b)) for a, b in result]
        finally:
            conn.close()

    def drop_schema(self):
        if self.adapter != "postgres":
            return
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute('DROP SCHEMA IF EXISTS "' + self.pg_schema + '" CASCADE')
        finally:
            conn.close()


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_011_add_and_remove_named_checks(adapter, tmp_path, capfd):
    pg_schema = None
    if adapter == "postgres":
        if not os.environ.get("DMT_TEST_POSTGRES_DSN"):
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pytest.importorskip("psycopg")
        pg_schema = "dmt_cs_safe_011_" + uuid.uuid4().hex[:12]
    else:
        pytest.importorskip("duckdb")

    project_dir = str(tmp_path.resolve())
    _write_project(project_dir, adapter, pg_schema)
    db = _Db(adapter, project_dir, pg_schema)

    try:
        # Given: score with ck_a and ck_b, applied, row (1, 5) inserted
        _write_model(project_dir, [("ck_a", "n >= 0"), ("ck_b", "n <= 100")])
        code, out = _run(capfd, project_dir, "apply")
        assert code == 0, out
        db.insert(1, 5)
        assert db.rows() == [(1, 5)]

        # When: ck_c is added
        _write_model(
            project_dir,
            [("ck_a", "n >= 0"), ("ck_b", "n <= 100"), ("ck_c", "n <> 7")],
        )
        code, out = _run(capfd, project_dir, "apply", "--allow-destructive")
        assert code == 0, out
        assert "Converged" in out, out
        code, out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert code == 0, out

        assert not db.try_insert(2, 101), "(2, 101) was accepted although ck_b holds"
        assert not db.try_insert(2, 7), "(2, 7) was accepted although ck_c was added"
        assert db.rows() == [(1, 5)]

        # Then ck_b is removed
        _write_model(project_dir, [("ck_a", "n >= 0"), ("ck_c", "n <> 7")])
        code, out = _run(capfd, project_dir, "apply", "--allow-destructive")
        assert code == 0, out
        assert "Converged" in out, out
        code, out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert code == 0, out

        assert not db.try_insert(2, 7), "(2, 7) was accepted although ck_c holds"
        assert not db.try_insert(2, -1), "(2, -1) was accepted although ck_a holds"
        db.insert(2, 101)

        rows = db.rows()
        assert (1, 5) in rows
        assert rows == [(1, 5), (2, 101)]
    finally:
        db.drop_schema()