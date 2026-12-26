# hotdocs-criterion: sha256:eeba1e2f91dcc22f1e824f1b70fbe0e8889eabb8df43afbbc263a845ed8f7638
"""CS-RI-003: constraint fixtures pass on duckdb and postgres.

Given, for each of a duckdb target and a postgres target, an applied
project where orders references customer, with the entity check
"amount >= 0" on orders, and a fixtures file holding one_customer,
orphan_order and negative_amount, when "dmt test --fixtures" runs,
then it exits 0 on both targets and prints
"Fixtures: 3 passed, 0 failed, 0 errored"; on postgres orphan_order is
reported as rejected, on duckdb as caught; and afterwards both tables
are empty.
"""

import json
import os
import uuid
from pathlib import Path

import pytest

import deploy_task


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
    "    setup:\n"
    "      - one_customer\n"
    "    insert:\n"
    "      orders:\n"
    "        - id: 1\n"
    "          customer_id: 99\n"
    "          amount: 5\n"
    "    expect: rejected_or_caught\n"
    "  - name: negative_amount\n"
    "    setup:\n"
    "      - one_customer\n"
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
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for key, value in output_lines:
        profiles += "      " + key + ": " + q(value) + "\n"
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    (project_dir / "models").mkdir()
    (project_dir / "models" / "shop.yml").write_text(MODEL_YML, encoding="utf-8")
    (project_dir / "fixtures").mkdir()
    (project_dir / "fixtures" / "billing.yml").write_text(
        FIXTURES_YML, encoding="utf-8"
    )


def run_dmt(verb_args, project_dir, capsys):
    capsys.readouterr()
    argv = list(verb_args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def check_fixture_run(project_dir, capsys, expected_orphan_outcome):
    code, output = run_dmt(["apply"], project_dir, capsys)
    assert code == 0, "dmt apply failed:\n" + output

    code, output = run_dmt(["test", "--fixtures"], project_dir, capsys)
    assert code == 0, "dmt test --fixtures did not exit 0:\n" + output
    assert "Fixtures: 3 passed, 0 failed, 0 errored" in output, output

    run_results_path = Path(project_dir) / "target" / "run_results.json"
    assert run_results_path.is_file(), "target/run_results.json was not written"
    run_results = json.loads(run_results_path.read_text(encoding="utf-8"))
    assert field(run_results, "command") == "test"
    assert field(run_results, "status") == "pass"
    results = field(run_results, "results")
    by_name = {field(r, "name"): r for r in results}
    assert set(by_name) == {"one_customer", "orphan_order", "negative_amount"}
    for name, result in by_name.items():
        assert field(result, "status") == "pass", (name, result)
    assert field(by_name["one_customer"], "outcome") == "accepted"
    assert field(by_name["orphan_order"], "outcome") == expected_orphan_outcome, (
        by_name["orphan_order"]
    )
    assert field(by_name["negative_amount"], "outcome") in ("rejected", "caught")


def test_cs_ri_003_duckdb(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = str((project_dir / "dev.duckdb").resolve())
    write_project(
        project_dir,
        [("type", "duckdb"), ("path", db_path), ("schema", "main")],
    )

    check_fixture_run(project_dir, capsys, "caught")

    con = duckdb.connect(db_path)
    try:
        customers = con.execute("SELECT COUNT(*) FROM main.customer").fetchone()[0]
        orders = con.execute("SELECT COUNT(*) FROM main.orders").fetchone()[0]
    finally:
        con.close()
    assert customers == 0
    assert orders == 0


def test_cs_ri_003_postgres(tmp_path, capsys):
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
        check_fixture_run(project_dir, capsys, "rejected")

        with psycopg.connect(dsn, autocommit=True) as con:
            with con.cursor() as cur:
                cur.execute('SELECT COUNT(*) FROM "' + schema + '".customer')
                customers = cur.fetchone()[0]
                cur.execute('SELECT COUNT(*) FROM "' + schema + '".orders')
                orders = cur.fetchone()[0]
        assert customers == 0
        assert orders == 0
    finally:
        with psycopg.connect(dsn, autocommit=True) as con:
            with con.cursor() as cur:
                cur.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')