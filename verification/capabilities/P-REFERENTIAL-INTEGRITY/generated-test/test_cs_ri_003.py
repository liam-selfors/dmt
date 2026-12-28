# hotdocs-criterion: sha256:ac997f700cc04a90924ddb3469176cbf0e1436b863d542cbc10527876e69938a
"""CS-RI-003: constraint fixtures on duckdb and postgres.

Given, for each of a duckdb target and a postgres target, an applied
project where orders references customer, with the entity check
"amount >= 0" on orders, and a fixtures file holding one_customer,
orphan_order and negative_amount, when "dmt test --fixtures" runs, then
it exits 0 on both targets and prints "Fixtures: 3 passed, 0 failed,
0 errored"; on postgres orphan_order is reported as rejected, on duckdb
as caught; and afterwards both tables are empty.
"""

import json
import os
import uuid

import pytest

import conformance_task
import connectors
import constraint_fixtures
import deploy_task
import dialect_bigquery
import dialect_core
import dialect_databricks
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_snowflake
import dialect_tsql
import integrity_tests
import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "  - name: orders\n"
    "    checks:\n"
    "      - expression: " + repr("amount >= 0") + "\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
    "      - name: amount\n"
    "        type: " + repr("decimal(12,2)") + "\n"
)

FIXTURES_YML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: one_customer\n"
    "    insert:\n"
    "      customer:\n"
    "        - {id: 1}\n"
    "    expect: accepted\n"
    "  - name: orphan_order\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 99, amount: 5}\n"
    "    expect: rejected_or_caught\n"
    "  - name: negative_amount\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 2, customer_id: 1, amount: -1}\n"
    "    expect: rejected_or_caught\n"
)


def write_project(project_dir, output_lines):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    os.makedirs(os.path.join(project_dir, "fixtures"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n" + "".join("      " + line + "\n" for line in output_lines)
        )
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as fh:
        fh.write(MODEL_YML)
    with open(os.path.join(project_dir, "fixtures", "billing.yml"), "w") as fh:
        fh.write(FIXTURES_YML)


def run_dmt(verb_args, project_dir):
    argv = list(verb_args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    return deploy_task.main(argv)


def count_rows_duckdb(db_path, schema, table):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        return con.execute("SELECT COUNT(*) FROM " + schema + "." + table).fetchone()[0]
    finally:
        con.close()


def count_rows_postgres(dsn, schema, table):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as con:
        with con.cursor() as cur:
            cur.execute('SELECT COUNT(*) FROM "' + schema + '"."' + table + '"')
            return cur.fetchone()[0]


def drop_postgres_schema(dsn, schema):
    try:
        import psycopg
    except ImportError:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as con:
            with con.cursor() as cur:
                cur.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


def check_fixture_run(project_dir, capfd, expected_orphan_outcome):
    capfd.readouterr()
    code = run_dmt(["test", "--fixtures"], project_dir)
    out, err = capfd.readouterr()
    combined = out + err
    assert code == 0, combined
    assert "Fixtures: 3 passed, 0 failed, 0 errored" in combined, combined

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path), "run_results.json not written"
    with open(rr_path) as fh:
        rr = json.load(fh)
    results = {field(r, "name"): r for r in field(rr, "results")}
    assert set(results) == {"one_customer", "orphan_order", "negative_amount"}
    for name, r in results.items():
        assert field(r, "status") == "pass", (name, r)
    assert field(results["one_customer"], "outcome") == "accepted"
    assert field(results["orphan_order"], "outcome") == expected_orphan_outcome, results["orphan_order"]
    assert field(results["negative_amount"], "outcome") in ("rejected", "caught")
    return combined


def test_cs_ri_003_duckdb(tmp_path, capfd):
    pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = os.path.join(project_dir, "dev.duckdb")
    write_project(
        project_dir,
        ["type: duckdb", "path: " + repr(db_path), "schema: main"],
    )

    capfd.readouterr()
    code = run_dmt(["apply"], project_dir)
    out, err = capfd.readouterr()
    assert code == 0, out + err

    check_fixture_run(project_dir, capfd, "caught")

    assert count_rows_duckdb(db_path, "main", "customer") == 0
    assert count_rows_duckdb(db_path, "main", "orders") == 0


def test_cs_ri_003_postgres(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    pytest.importorskip("psycopg")
    schema = "dmt_cs_ri_003_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    write_project(
        project_dir,
        ["type: postgres", "dsn: " + repr(dsn), "schema: " + repr(schema)],
    )
    try:
        capfd.readouterr()
        code = run_dmt(["apply"], project_dir)
        out, err = capfd.readouterr()
        assert code == 0, out + err

        check_fixture_run(project_dir, capfd, "rejected")

        assert count_rows_postgres(dsn, schema, "customer") == 0
        assert count_rows_postgres(dsn, schema, "orders") == 0
    finally:
        drop_postgres_schema(dsn, schema)