# hotdocs-criterion: sha256:e69aa335473af77c79386fe74fb985b09c6fcbbb7729164ae605e51b72e5b4bb
"""CS-SAFE-010: two checks on one column (from a domain) and two entity
checks on another converge on duckdb and postgres (issue #41)."""

import json
import os
import uuid

import pytest

import deploy_task


MODEL_YML = (
    "version: 1\n"
    "domains:\n"
    "  - name: percent\n"
    "    type: integer\n"
    "    checks:\n"
    "      - \"{column} >= 0\"\n"
    "      - \"{column} <= 100\"\n"
    "entities:\n"
    "  - name: score\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: n\n"
    "        type: bigint\n"
    "      - name: share\n"
    "        domain: percent\n"
    "    checks:\n"
    "      - name: ck_a\n"
    "        expression: \"n >= 0\"\n"
    "      - name: ck_b\n"
    "        expression: \"n <= 100\"\n"
)

BAD_ROWS = [(1, 101, 5), (1, -1, 5), (1, 5, 101), (1, 5, -1)]


def _write_project(project_dir, output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            + "".join("      " + line + "\n" for line in output_lines)
        )
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    with open(os.path.join(models, "score.yml"), "w") as fh:
        fh.write(MODEL_YML)


def _run(capfd, project_dir, *args):
    capfd.readouterr()
    argv = list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


class _DuckTarget:
    def __init__(self, project_dir):
        self.project_dir = project_dir
        self.path = os.path.join(project_dir, "dev.duckdb")

    def output_lines(self):
        return [
            "type: duckdb",
            "path: " + json.dumps(self.path),
            "schema: main",
        ]

    def try_insert(self, row):
        import duckdb

        con = duckdb.connect(database=self.path)
        try:
            con.execute(
                "INSERT INTO main.score (id, n, share) VALUES (?, ?, ?)", list(row)
            )
            return True
        except Exception:
            return False
        finally:
            con.close()

    def cleanup(self):
        pass


class _PgTarget:
    def __init__(self, project_dir, dsn):
        self.project_dir = project_dir
        self.dsn = dsn
        self.schema = "dmt_cs_safe_010_" + uuid.uuid4().hex[:10]

    def output_lines(self):
        return [
            "type: postgres",
            "dsn: " + json.dumps(self.dsn),
            "schema: " + self.schema,
        ]

    def try_insert(self, row):
        import psycopg

        with psycopg.connect(self.dsn, autocommit=True) as con:
            try:
                con.execute(
                    'INSERT INTO "' + self.schema + '".score (id, n, share) '
                    "VALUES (%s, %s, %s)",
                    list(row),
                )
                return True
            except Exception:
                return False

    def cleanup(self):
        try:
            import psycopg

            with psycopg.connect(self.dsn, autocommit=True) as con:
                con.execute('DROP SCHEMA IF EXISTS "' + self.schema + '" CASCADE')
        except Exception:
            pass


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_010_two_checks_on_one_column_converge(adapter, tmp_path, capfd):
    project_dir = str(tmp_path)
    if adapter == "duckdb":
        target = _DuckTarget(project_dir)
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        target = _PgTarget(project_dir, dsn)

    _write_project(project_dir, target.output_lines())
    try:
        code, output = _run(capfd, project_dir, "apply")
        assert code == 0, output
        assert "Converged" in output, output

        code, output = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert code == 0, output

        for row in BAD_ROWS:
            assert target.try_insert(row) is False, (
                "inserting " + repr(row) + " into score should fail"
            )

        # sanity: a row satisfying every check is accepted, so the failures
        # above came from the checks rather than from the insert itself
        assert target.try_insert((1, 5, 5)) is True
    finally:
        target.cleanup()