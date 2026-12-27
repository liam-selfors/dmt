# hotdocs-criterion: sha256:f37c08ea82f9d528e4e18e77c892b3ae0066532085e7d68e253319885fe134bd
"""CS-SAFE-010: a domain with two checks plus two entity checks on another
column converge on duckdb and postgres, and every check is enforced
(issue #41: DuckDB gives both checks on a column one name)."""

import json
import os
import uuid

import pytest

import deploy_task


DOMAIN_CHECK_LOW = "{" + "column" + "} >= 0"
DOMAIN_CHECK_HIGH = "{" + "column" + "} <= 100"

MODEL_YAML = (
    "version: 1\n"
    + "domains:\n"
    + "  - name: percent\n"
    + "    type: integer\n"
    + "    checks:\n"
    + "      - " + json.dumps(DOMAIN_CHECK_LOW) + "\n"
    + "      - " + json.dumps(DOMAIN_CHECK_HIGH) + "\n"
    + "entities:\n"
    + "  - name: score\n"
    + "    columns:\n"
    + "      - name: id\n"
    + "        type: bigint\n"
    + "        primary_key: true\n"
    + "      - name: n\n"
    + "        type: bigint\n"
    + "      - name: share\n"
    + "        domain: percent\n"
    + "    checks:\n"
    + "      - name: ck_a\n"
    + "        expression: " + json.dumps("n >= 0") + "\n"
    + "      - name: ck_b\n"
    + "        expression: " + json.dumps("n <= 100") + "\n"
)

BAD_ROWS = [(1, 101, 5), (1, -1, 5), (1, 5, 101), (1, 5, -1)]


def write_project(project_dir, output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
    )
    for key, value in output_lines:
        profiles += "      " + key + ": " + json.dumps(value) + "\n"
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(profiles)
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "models", "score.yml"), "w") as f:
        f.write(MODEL_YAML)


def run(capfd, project_dir, *args):
    capfd.readouterr()
    argv = list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


@pytest.fixture(params=["duckdb", "postgres"])
def target(request, tmp_path):
    project_dir = str(tmp_path.resolve())
    if request.param == "duckdb":
        db_path = os.path.join(project_dir, "dev.duckdb")
        write_project(
            project_dir,
            [("type", "duckdb"), ("path", db_path), ("schema", "main")],
        )
        yield {"adapter": "duckdb", "dir": project_dir, "path": db_path, "schema": "main"}
        return

    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    import psycopg

    schema = "dmt_cs_safe_010_" + uuid.uuid4().hex[:12]
    write_project(
        project_dir,
        [("type", "postgres"), ("dsn", dsn), ("schema", schema)],
    )
    try:
        yield {"adapter": "postgres", "dir": project_dir, "dsn": dsn, "schema": schema}
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


class _Db:
    def __init__(self, target):
        self.target = target
        if target["adapter"] == "duckdb":
            import duckdb

            self.conn = duckdb.connect(database=target["path"])
        else:
            import psycopg

            self.conn = psycopg.connect(target["dsn"], autocommit=True)
        self.table = '"' + target["schema"] + '".score'

    def insert(self, row):
        sql = (
            "INSERT INTO " + self.table + " (id, n, share) VALUES ("
            + str(int(row[0])) + ", " + str(int(row[1])) + ", " + str(int(row[2])) + ")"
        )
        self.conn.execute(sql)

    def count(self):
        cur = self.conn.execute("SELECT count(*) FROM " + self.table)
        return cur.fetchone()[0]

    def close(self):
        self.conn.close()


def test_cs_safe_010_domain_and_entity_checks_converge_and_enforce(target, capfd):
    project_dir = target["dir"]

    apply_code, apply_out = run(capfd, project_dir, "apply")
    assert apply_code == 0, apply_out
    assert "Converged" in apply_out, apply_out

    plan_code, plan_out = run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert plan_code == 0, plan_out

    db = _Db(target)
    try:
        for row in BAD_ROWS:
            failed = False
            try:
                db.insert(row)
            except Exception:
                failed = True
            assert failed, "inserting " + repr(row) + " into score succeeded"
        assert db.count() == 0
        # Sanity: the table accepts a row satisfying every check, so the
        # failures above came from the checks.
        db.insert((1, 5, 5))
        assert db.count() == 1
    finally:
        db.close()