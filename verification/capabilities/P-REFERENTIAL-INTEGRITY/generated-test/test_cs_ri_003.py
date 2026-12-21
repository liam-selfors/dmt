# hotdocs-criterion: sha256:cbc20f0e29e076ffcc1679555f190ed64e457c73adfbab121d62ff1b21571293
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

import deploy_task


SUMMARY_LINE = "Fixtures: 3 passed, 0 failed, 0 errored"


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
    "      - expression: \"amount >= 0\"\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
)

FIXTURES_YML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: one_customer\n"
    "    insert:\n"
    "      customer:\n"
    "        - id: 1\n"
    "    expect: accepted\n"
    "  - name: orphan_order\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - id: 1\n"
    "          customer_id: 99\n"
    "          amount: 5\n"
    "    expect: rejected_or_caught\n"
    "  - name: negative_amount\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - id: 2\n"
    "          customer_id: 1\n"
    "          amount: -1\n"
    "    expect: rejected_or_caught\n"
)


def write_project(project_dir, output_lines):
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
    for key, value in output_lines:
        profiles += "      " + key + ": " + json.dumps(value) + "\n"
    (project_dir / "profiles.yml").write_text(profiles)
    (project_dir / "models").mkdir()
    (project_dir / "models" / "shop.yml").write_text(MODEL_YML)
    (project_dir / "fixtures").mkdir()
    (project_dir / "fixtures" / "shop.yml").write_text(FIXTURES_YML)


def run_dmt(capfd, project_dir, *args):
    argv = list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    capfd.readouterr()
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def fixture_outcomes(project_dir):
    path = Path(project_dir) / "target" / "run_results.json"
    assert path.is_file(), "target/run_results.json was not written"
    data = json.loads(path.read_text())
    outcomes = {}
    for result in data["results"]:
        outcomes[field(result, "name")] = result
    return data, outcomes


def check_fixture_run(capfd, project_dir, expected_orphan_outcome):
    code, output = run_dmt(capfd, project_dir, "apply")
    assert code == 0, "dmt apply failed:\n" + output

    code, output = run_dmt(capfd, project_dir, "test", "--fixtures")
    assert code == 0, "dmt test --fixtures did not exit 0:\n" + output
    assert SUMMARY_LINE in output, output

    data, outcomes = fixture_outcomes(project_dir)
    assert data["status"] == "pass", data
    assert set(outcomes) == {"one_customer", "orphan_order", "negative_amount"}
    for name, result in outcomes.items():
        assert field(result, "status") == "pass", (name, result)
    assert field(outcomes["one_customer"], "outcome") == "accepted"
    assert (
        field(outcomes["orphan_order"], "outcome") == expected_orphan_outcome
    ), outcomes["orphan_order"]
    assert field(outcomes["negative_amount"], "outcome") in (
        "rejected",
        "caught",
    ), outcomes["negative_amount"]


def test_cs_ri_003_duckdb(tmp_path, capfd):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = str(project_dir / "dev.duckdb")
    write_project(
        project_dir,
        [("type", "duckdb"), ("path", db_path), ("schema", "main")],
    )

    check_fixture_run(capfd, project_dir, "caught")

    con = duckdb.connect(db_path)
    try:
        for table in ("orders", "customer"):
            count = con.execute(
                "SELECT COUNT(*) FROM main." + table
            ).fetchone()[0]
            assert count == 0, table + " is not empty: " + str(count)
    finally:
        con.close()


def test_cs_ri_003_postgres(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_ri_003_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    write_project(
        project_dir,
        [("type", "postgres"), ("dsn", dsn), ("schema", schema)],
    )

    try:
        check_fixture_run(capfd, project_dir, "rejected")

        with psycopg.connect(dsn, autocommit=True) as con:
            for table in ("orders", "customer"):
                row = con.execute(
                    "SELECT COUNT(*) FROM " + schema + "." + table
                ).fetchone()
                assert row[0] == 0, table + " is not empty: " + str(row[0])
    finally:
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")