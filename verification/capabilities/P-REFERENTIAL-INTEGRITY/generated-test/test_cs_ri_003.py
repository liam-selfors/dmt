# hotdocs-criterion: sha256:870e901f426ccef19b0c65e5721e41831fb0ecc35df7a96c706988fefbbd98e6
import json
import os
import uuid
from pathlib import Path

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


DMT_PROJECT = "name: shop\nconfig-version: 1\n"

MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "  - name: orders\n"
    "    checks:\n"
    "      - {expression: " + json.dumps("amount >= 0") + "}\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "      - {name: customer_id, type: bigint, references: " + json.dumps("ref('customer')") + "}\n"
    "      - {name: amount, type: " + json.dumps("decimal(12,2)") + "}\n"
)

FIXTURES = (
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
    (project_dir / "dmt_project.yml").write_text(DMT_PROJECT)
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
    (project_dir / "models" / "shop.yml").write_text(MODEL)
    (project_dir / "fixtures").mkdir()
    (project_dir / "fixtures" / "shop.yml").write_text(FIXTURES)


def run(verb_args, project_dir):
    argv = list(verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    return deploy_task.main(argv)


def run_scenario(project_dir, capsys):
    rc = run(["apply"], project_dir)
    out = capsys.readouterr()
    assert rc == 0, "apply failed: " + out.out + out.err

    rc = run(["test", "--fixtures"], project_dir)
    out = capsys.readouterr()
    text = out.out + out.err
    assert rc == 0, text
    assert "Fixtures: 3 passed, 0 failed, 0 errored" in text, text

    rr_path = project_dir / "target" / "run_results.json"
    assert rr_path.is_file()
    rr = json.loads(rr_path.read_text())
    results = field(rr, "results")
    by_name = {field(r, "name"): r for r in results}
    assert set(by_name) == {"one_customer", "orphan_order", "negative_amount"}
    for r in results:
        assert field(r, "status") == "pass"
    return by_name, text


def test_cs_ri_003_duckdb(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    db_path = project_dir / "dev.duckdb"
    write_project(project_dir, [
        "type: duckdb",
        "path: " + json.dumps(str(db_path)),
        "schema: main",
    ])

    by_name, _ = run_scenario(project_dir, capsys)
    assert field(by_name["orphan_order"], "outcome") == "caught"

    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        assert con.execute("SELECT COUNT(*) FROM main.orders").fetchall()[0][0] == 0
        assert con.execute("SELECT COUNT(*) FROM main.customer").fetchall()[0][0] == 0
    finally:
        con.close()


def test_cs_ri_003_postgres(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_ri_003_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    write_project(project_dir, [
        "type: postgres",
        "dsn: " + json.dumps(dsn),
        "schema: " + schema,
    ])

    try:
        by_name, _ = run_scenario(project_dir, capsys)
        assert field(by_name["orphan_order"], "outcome") == "rejected"

        with psycopg.connect(dsn, autocommit=True) as con:
            with con.cursor() as cur:
                cur.execute('SELECT COUNT(*) FROM "' + schema + '".orders')
                assert cur.fetchone()[0] == 0
                cur.execute('SELECT COUNT(*) FROM "' + schema + '".customer')
                assert cur.fetchone()[0] == 0
    finally:
        with psycopg.connect(dsn, autocommit=True) as con:
            with con.cursor() as cur:
                cur.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')