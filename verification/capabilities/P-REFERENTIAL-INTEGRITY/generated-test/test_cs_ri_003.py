# hotdocs-criterion: sha256:9ed4d52d65c59d1904de0cb53aa6f660a35d002824651f0ae1c48cbb3f7ec4e8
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


def write_project(project_dir, output_yaml_lines):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "".join("      " + line + "\n" for line in output_yaml_lines)
    )
    (project_dir / "models").mkdir()
    (project_dir / "models" / "shop.yml").write_text(MODEL_YML)
    (project_dir / "fixtures").mkdir()
    (project_dir / "fixtures" / "shop.yml").write_text(FIXTURES_YML)


def run(verb_args, project_dir):
    d = str(project_dir)
    return deploy_task.main(list(verb_args) + ["--project-dir", d, "--profiles-dir", d])


def count_duckdb(path, table):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=path, read_only=True)
    try:
        return con.execute("SELECT COUNT(*) FROM main." + table).fetchone()[0]
    finally:
        con.close()


def count_postgres(dsn, schema, table):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as con:
        with con.cursor() as cur:
            cur.execute('SELECT COUNT(*) FROM "' + schema + '"."' + table + '"')
            return cur.fetchone()[0]


def drop_postgres_schema(dsn, schema):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as con:
        with con.cursor() as cur:
            cur.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


def check_fixture_run(project_dir, capsys, expected_orphan_outcome):
    capsys.readouterr()
    code = run(["test", "--fixtures"], project_dir)
    out = capsys.readouterr()
    text = out.out + out.err
    assert code == 0, text
    assert "Fixtures: 3 passed, 0 failed, 0 errored" in text, text

    results_path = project_dir / "target" / "run_results.json"
    assert results_path.is_file(), text
    data = json.loads(results_path.read_text())
    results = data["results"]
    by_name = {field(r, "name"): r for r in results}
    assert set(by_name) == {"one_customer", "orphan_order", "negative_amount"}
    for r in results:
        assert field(r, "status") == "pass", r
    assert field(by_name["orphan_order"], "outcome") == expected_orphan_outcome
    assert field(by_name["one_customer"], "outcome") == "accepted"
    assert field(by_name["negative_amount"], "outcome") in ("rejected", "caught")


def test_cs_ri_003_duckdb(tmp_path, capsys):
    pytest.importorskip("duckdb")
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    db_path = str(project_dir / "dev.duckdb")
    write_project(
        project_dir,
        ["type: duckdb", "path: " + repr(db_path), "schema: main"],
    )

    code = run(["apply"], project_dir)
    captured = capsys.readouterr()
    assert code == 0, captured.out + captured.err

    check_fixture_run(project_dir, capsys, "caught")

    assert count_duckdb(db_path, "customer") == 0
    assert count_duckdb(db_path, "orders") == 0


def test_cs_ri_003_postgres(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    pytest.importorskip("psycopg")
    schema = "dmt_cs_ri_003_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    write_project(
        project_dir,
        ["type: postgres", "dsn: " + repr(dsn), "schema: " + repr(schema)],
    )
    try:
        code = run(["apply"], project_dir)
        captured = capsys.readouterr()
        assert code == 0, captured.out + captured.err

        check_fixture_run(project_dir, capsys, "rejected")

        assert count_postgres(dsn, schema, "customer") == 0
        assert count_postgres(dsn, schema, "orders") == 0
    finally:
        drop_postgres_schema(dsn, schema)