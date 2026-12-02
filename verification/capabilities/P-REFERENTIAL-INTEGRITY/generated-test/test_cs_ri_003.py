# hotdocs-criterion: sha256:0bb9aa82ed704bffb68eea5bab48b13b6e20abe0719768021221a4a679916576
"""CS-RI-003: constraint fixtures pass on duckdb and postgres.

orphan_order is rejected natively on postgres, caught by an integrity
test on duckdb, and the fixture rows are gone afterwards.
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


MODEL_FILE = (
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

FIXTURES_FILE = (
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
    for line in output_lines:
        profiles += "      " + line + "\n"
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    (project_dir / "models").mkdir()
    (project_dir / "models" / "shop.yml").write_text(MODEL_FILE, encoding="utf-8")
    (project_dir / "fixtures").mkdir()
    (project_dir / "fixtures" / "billing.yml").write_text(FIXTURES_FILE, encoding="utf-8")


def run(verb_args, project_dir):
    d = str(project_dir)
    return deploy_task.main(list(verb_args) + ["--project-dir", d, "--profiles-dir", d])


def apply_and_run_fixtures(project_dir, capfd):
    rc_apply = run(["apply"], project_dir)
    apply_out = capfd.readouterr()
    assert rc_apply == 0, (
        "dmt apply failed with " + repr(rc_apply) + "\n" + apply_out.out + apply_out.err
    )

    rc = run(["test", "--fixtures"], project_dir)
    captured = capfd.readouterr()
    output = captured.out + captured.err
    return rc, output


def read_fixture_results(project_dir):
    path = Path(project_dir) / "target" / "run_results.json"
    assert path.is_file(), "target/run_results.json was not written"
    data = json.loads(path.read_text(encoding="utf-8"))
    results = {}
    for r in field(data, "results"):
        results[field(r, "name")] = r
    return data, results


def check_common(rc, output, project_dir, expected_orphan_outcome):
    assert rc == 0, "dmt test --fixtures exited " + repr(rc) + "\n" + output
    assert SUMMARY_LINE in output, output

    data, results = read_fixture_results(project_dir)
    assert field(data, "status") == "pass"
    assert set(results) == {"one_customer", "orphan_order", "negative_amount"}
    for name, r in results.items():
        assert field(r, "status") == "pass", name + ": " + repr(r)

    assert field(results["one_customer"], "outcome") == "accepted"
    assert field(results["orphan_order"], "outcome") == expected_orphan_outcome, repr(
        results["orphan_order"]
    )
    assert field(results["negative_amount"], "outcome") in ("rejected", "caught")


def test_cs_ri_003_duckdb(tmp_path, capfd):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    db_path = str(project_dir / "dev.duckdb")
    write_project(
        project_dir,
        [
            "type: duckdb",
            "path: " + json.dumps(db_path),
            "schema: main",
        ],
    )

    rc, output = apply_and_run_fixtures(project_dir, capfd)
    check_common(rc, output, project_dir, "caught")

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        for table in ("orders", "customer"):
            count = con.execute("SELECT COUNT(*) FROM main." + table).fetchone()[0]
            assert count == 0, table + " still holds " + repr(count) + " rows"
    finally:
        con.close()


def test_cs_ri_003_postgres(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_ri_003_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    write_project(
        project_dir,
        [
            "type: postgres",
            "dsn: " + json.dumps(dsn),
            "schema: " + schema,
        ],
    )

    try:
        rc, output = apply_and_run_fixtures(project_dir, capfd)
        check_common(rc, output, project_dir, "rejected")

        with psycopg.connect(dsn, autocommit=True) as con:
            for table in ("orders", "customer"):
                cur = con.execute('SELECT COUNT(*) FROM "' + schema + '".' + table)
                count = cur.fetchone()[0]
                assert count == 0, table + " still holds " + repr(count) + " rows"
    finally:
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')