# hotdocs-criterion: sha256:0d63df7a219c52be9b344800fe162148e28954c653196c6df1bf358dd9c5924a
"""CS-RI-003: constraint fixtures pass on duckdb and postgres.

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
from pathlib import Path

import pytest

import conformance_task  # noqa: F401
import connectors  # noqa: F401
import constraint_fixtures  # noqa: F401
import deploy_task
import dialect_bigquery  # noqa: F401
import dialect_core  # noqa: F401
import dialect_databricks  # noqa: F401
import dialect_duckdb  # noqa: F401
import dialect_oracle  # noqa: F401
import dialect_postgres  # noqa: F401
import dialect_redshift  # noqa: F401
import dialect_snowflake  # noqa: F401
import dialect_tsql  # noqa: F401
import integrity_tests  # noqa: F401
import migration_planner  # noqa: F401


SUMMARY_LINE = "Fixtures: 3 passed, 0 failed, 0 errored"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def q(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(value)


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "  - name: orders\n"
    "    checks:\n"
    "      - {expression: " + q("amount >= 0") + "}\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "      - {name: customer_id, type: bigint, references: " + q("ref('customer')") + "}\n"
    "      - {name: amount, type: " + q("decimal(12,2)") + "}\n"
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


def write_project(project_dir, output_yaml_lines):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for line in output_yaml_lines:
        profiles = profiles + "      " + line + "\n"
    (project_dir / "profiles.yml").write_text(profiles)
    (project_dir / "models").mkdir()
    (project_dir / "models" / "shop.yml").write_text(MODEL_YML)
    (project_dir / "fixtures").mkdir()
    (project_dir / "fixtures" / "billing.yml").write_text(FIXTURES_YML)


def run_dmt(verb_args, project_dir):
    d = str(project_dir)
    argv = list(verb_args) + ["--project-dir", d, "--profiles-dir", d]
    return deploy_task.main(argv)


@pytest.fixture(params=["duckdb", "postgres"])
def target(request, tmp_path):
    adapter = request.param
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    if adapter == "duckdb":
        duckdb = pytest.importorskip("duckdb")
        db_path = str(project_dir / "dev.duckdb")
        write_project(
            project_dir,
            ["type: duckdb", "path: " + q(db_path), "schema: main"],
        )

        def count_rows(table):
            con = duckdb.connect(db_path)
            try:
                return con.execute(
                    "SELECT COUNT(*) FROM main." + table
                ).fetchall()[0][0]
            finally:
                con.close()

        yield {"adapter": adapter, "dir": project_dir, "count": count_rows}
        return

    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_ri003_" + uuid.uuid4().hex[:12]
    write_project(
        project_dir,
        ["type: postgres", "dsn: " + q(dsn), "schema: " + q(schema)],
    )

    def count_rows(table):
        with psycopg.connect(dsn, autocommit=True) as con:
            with con.cursor() as cur:
                cur.execute('SELECT COUNT(*) FROM "' + schema + '".' + table)
                return cur.fetchone()[0]

    try:
        yield {"adapter": adapter, "dir": project_dir, "count": count_rows}
    finally:
        with psycopg.connect(dsn, autocommit=True) as con:
            with con.cursor() as cur:
                cur.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


def test_cs_ri_003_fixtures_pass_on_duckdb_and_postgres(target, capfd):
    project_dir = target["dir"]
    adapter = target["adapter"]

    # Given an applied project.
    apply_code = run_dmt(["apply"], project_dir)
    applied = capfd.readouterr()
    assert apply_code == 0, (
        "dmt apply failed on " + adapter + ":\n" + applied.out + applied.err
    )

    # When "dmt test --fixtures" runs.
    code = run_dmt(["test", "--fixtures"], project_dir)
    captured = capfd.readouterr()
    output = captured.out + captured.err

    # Then it exits 0 and prints the summary.
    assert code == 0, "dmt test --fixtures exited " + repr(code) + ":\n" + output
    assert SUMMARY_LINE in output, output

    # orphan_order is rejected on postgres, caught on duckdb.
    run_results_path = project_dir / "target" / "run_results.json"
    assert run_results_path.is_file(), "run_results.json was not written"
    run_results = json.loads(run_results_path.read_text())
    assert field(run_results, "command") == "test"
    assert field(run_results, "status") == "pass"
    results = {field(r, "name"): r for r in field(run_results, "results")}
    assert set(results) == {"one_customer", "orphan_order", "negative_amount"}
    for name, result in results.items():
        assert field(result, "status") == "pass", (name, result)

    assert field(results["one_customer"], "outcome") == "accepted"
    expected_orphan = "rejected" if adapter == "postgres" else "caught"
    assert field(results["orphan_order"], "outcome") == expected_orphan, (
        results["orphan_order"]
    )
    if expected_orphan == "caught":
        assert field(results["orphan_order"], "caught_by"), results["orphan_order"]
    assert field(results["negative_amount"], "outcome") in ("rejected", "caught")

    # Afterwards both tables are empty.
    assert target["count"]("customer") == 0
    assert target["count"]("orders") == 0