# hotdocs-criterion: sha256:b692990da39501616cc53646bc626e477c16be642f8c967d247adb50b753aea7
import json
import os
import uuid
from pathlib import Path

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "  - name: orders\n"
    "    checks:\n"
    "      - {expression: \"amount >= 0\"}\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "      - {name: customer_id, type: bigint, references: \"ref('customer')\"}\n"
    "      - {name: amount, type: \"decimal(12,2)\"}\n"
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
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for key, value in output_lines:
        profiles += "      " + key + ": " + json.dumps(value) + "\n"
    (project_dir / "profiles.yml").write_text(profiles)
    (project_dir / "models").mkdir(exist_ok=True)
    (project_dir / "models" / "shop.yml").write_text(MODEL_YML)
    (project_dir / "fixtures").mkdir(exist_ok=True)
    (project_dir / "fixtures" / "shop.yml").write_text(FIXTURES_YML)


def run_dmt(verb_args, project_dir, capsys):
    capsys.readouterr()
    argv = list(verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def read_fixture_outcomes(project_dir):
    path = Path(project_dir) / "target" / "run_results.json"
    assert path.is_file(), "run_results.json was not written"
    data = json.loads(path.read_text())
    outcomes = {}
    for result in data["results"]:
        outcomes[field(result, "name")] = field(result, "outcome")
    return data, outcomes


def check_scenario(project_dir, capsys, expected_orphan_outcome):
    code, out = run_dmt(["apply"], project_dir, capsys)
    assert code == 0, "dmt apply failed: " + out

    code, out = run_dmt(["test", "--fixtures"], project_dir, capsys)
    assert code == 0, "dmt test --fixtures exited " + repr(code) + ": " + out
    assert "Fixtures: 3 passed, 0 failed, 0 errored" in out, out

    data, outcomes = read_fixture_outcomes(project_dir)
    assert data["status"] == "pass"
    assert set(outcomes) == {"one_customer", "orphan_order", "negative_amount"}
    assert outcomes["orphan_order"] == expected_orphan_outcome, outcomes
    assert outcomes["one_customer"] == "accepted", outcomes
    assert outcomes["negative_amount"] in ("rejected", "caught"), outcomes


def test_cs_ri_003_duckdb(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "shop"
    db_path = str(project_dir.resolve() / "dev.duckdb") if project_dir.exists() else str(tmp_path.resolve() / "shop" / "dev.duckdb")
    write_project(project_dir, [("type", "duckdb"), ("path", db_path), ("schema", "main")])

    check_scenario(project_dir, capsys, "caught")

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        orders = con.execute("SELECT COUNT(*) FROM main.orders").fetchall()[0][0]
        customers = con.execute("SELECT COUNT(*) FROM main.customer").fetchall()[0][0]
    finally:
        con.close()
    assert orders == 0
    assert customers == 0


def test_cs_ri_003_postgres(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_ri_003_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "shop"
    write_project(project_dir, [("type", "postgres"), ("dsn", dsn), ("schema", schema)])

    try:
        check_scenario(project_dir, capsys, "rejected")

        con = psycopg.connect(dsn, autocommit=True)
        try:
            cur = con.cursor()
            cur.execute('SELECT COUNT(*) FROM "' + schema + '".orders')
            orders = cur.fetchone()[0]
            cur.execute('SELECT COUNT(*) FROM "' + schema + '".customer')
            customers = cur.fetchone()[0]
        finally:
            con.close()
        assert orders == 0
        assert customers == 0
    finally:
        try:
            con = psycopg.connect(dsn, autocommit=True)
            try:
                con.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
            finally:
                con.close()
        except Exception:
            pass