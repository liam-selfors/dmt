# hotdocs-criterion: sha256:b390587b9ca9916b8ecdbf1e76ea271f4cc56668c61efb241e81542e9a0fde59
"""CS-RI-003: constraint fixtures pass on duckdb and postgres.

On postgres the orphan order is rejected by the native foreign key, and
on duckdb it is caught by the generated integrity test. Afterwards both
tables are empty.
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


def write_project(project_dir, output_yml):
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "fixtures").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev: " + output_yml + "\n",
        encoding="utf-8",
    )
    (project_dir / "models" / "shop.yml").write_text(MODEL_YML, encoding="utf-8")
    (project_dir / "fixtures" / "constraints.yml").write_text(
        FIXTURES_YML, encoding="utf-8"
    )


def run_dmt(project_dir, *args):
    argv = list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    return deploy_task.main(argv)


def read_run_results(project_dir):
    path = Path(project_dir) / "target" / "run_results.json"
    assert path.is_file(), "run_results.json was not written"
    return json.loads(path.read_text(encoding="utf-8"))


def outcomes_by_name(run_results):
    results = field(run_results, "results")
    return {field(r, "name"): r for r in results}


def check_fixture_run(project_dir, capfd, expected_orphan_outcome):
    capfd.readouterr()
    code = run_dmt(project_dir, "apply")
    out = capfd.readouterr()
    assert code == 0, "apply failed:\n" + out.out + out.err

    code = run_dmt(project_dir, "test", "--fixtures")
    out = capfd.readouterr()
    text = out.out + out.err
    assert code == 0, "dmt test --fixtures exited " + repr(code) + ":\n" + text
    assert "Fixtures: 3 passed, 0 failed, 0 errored" in text, text

    run_results = read_run_results(project_dir)
    by_name = outcomes_by_name(run_results)
    assert set(by_name) == {"one_customer", "orphan_order", "negative_amount"}
    for name, result in by_name.items():
        assert field(result, "status") == "pass", (name, result)
    assert field(by_name["one_customer"], "outcome") == "accepted"
    assert field(by_name["orphan_order"], "outcome") == expected_orphan_outcome, by_name[
        "orphan_order"
    ]
    assert field(by_name["negative_amount"], "outcome") in ("rejected", "caught")
    return text


def test_cs_ri_003_duckdb(tmp_path, capfd):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = str((project_dir / "dev.duckdb").resolve())
    output_yml = (
        "{type: duckdb, path: " + json.dumps(db_path) + ", schema: main}"
    )
    write_project(project_dir, output_yml)

    check_fixture_run(project_dir, capfd, "caught")

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        for table in ("customer", "orders"):
            count = con.execute("SELECT COUNT(*) FROM main." + table).fetchone()[0]
            assert count == 0, table + " is not empty: " + repr(count)
    finally:
        con.close()


def test_cs_ri_003_postgres(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_ri003_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    output_yml = (
        "{type: postgres, dsn: " + json.dumps(dsn) + ", schema: " + json.dumps(schema) + "}"
    )
    write_project(project_dir, output_yml)

    try:
        check_fixture_run(project_dir, capfd, "rejected")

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