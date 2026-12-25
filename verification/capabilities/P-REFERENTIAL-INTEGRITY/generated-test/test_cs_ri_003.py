# hotdocs-criterion: sha256:e3b20f9e832e7b87a1f44232941a8776c366de58a5f1e53b1192a89dc4bdb822
"""CS-RI-003: constraint fixtures pass on duckdb and postgres.

orphan_order is rejected natively on postgres and caught by an integrity
test on duckdb; afterwards both tables are empty.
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


MODEL_YAML = (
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

FIXTURES_YAML = (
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


def write_project(project_dir, output_yaml):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + output_yaml
    )
    (project_dir / "models").mkdir()
    (project_dir / "models" / "shop.yml").write_text(MODEL_YAML)
    (project_dir / "fixtures").mkdir()
    (project_dir / "fixtures" / "shop.yml").write_text(FIXTURES_YAML)


def run(verb_args, project_dir, capsys):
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


def read_fixture_results(project_dir):
    path = Path(project_dir) / "target" / "run_results.json"
    assert path.is_file(), "run_results.json was not written"
    data = json.loads(path.read_text())
    results = {}
    for r in field(data, "results"):
        results[field(r, "name")] = r
    return data, results


def check_fixture_run(project_dir, capsys, expected_orphan_outcome):
    code, out = run(["apply"], project_dir, capsys)
    assert code == 0, "dmt apply failed:\n" + out

    code, out = run(["test", "--fixtures"], project_dir, capsys)
    assert code == 0, "dmt test --fixtures did not exit 0:\n" + out
    assert SUMMARY_LINE in out, out

    data, results = read_fixture_results(project_dir)
    assert set(results) == {"one_customer", "orphan_order", "negative_amount"}
    for name, r in results.items():
        assert field(r, "status") == "pass", (name, r)
    assert field(results["one_customer"], "outcome") == "accepted"
    assert field(results["orphan_order"], "outcome") == expected_orphan_outcome, (
        results["orphan_order"]
    )
    assert field(results["negative_amount"], "outcome") in ("rejected", "caught")


def test_cs_ri_003_duckdb(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = str(project_dir / "dev.duckdb")
    write_project(
        project_dir,
        "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
    )

    check_fixture_run(project_dir, capsys, "caught")

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        for table in ("customer", "orders"):
            count = con.execute("SELECT COUNT(*) FROM main." + table).fetchall()[0][0]
            assert count == 0, table + " is not empty: " + repr(count)
    finally:
        con.close()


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
        "      type: postgres\n"
        + "      dsn: " + repr(dsn) + "\n"
        + "      schema: " + repr(schema) + "\n",
    )

    try:
        check_fixture_run(project_dir, capsys, "rejected")

        with psycopg.connect(dsn, autocommit=True) as con:
            for table in ("customer", "orders"):
                cur = con.execute(
                    'SELECT COUNT(*) FROM "' + schema + '"."' + table + '"'
                )
                count = cur.fetchone()[0]
                assert count == 0, table + " is not empty: " + repr(count)
    finally:
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')