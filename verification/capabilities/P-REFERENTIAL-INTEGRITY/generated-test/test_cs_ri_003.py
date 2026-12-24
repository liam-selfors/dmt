# hotdocs-criterion: sha256:1115fd2d31f713346dbc40e5aa48ae87386277a29ac959587a33f61132bb6909
import json
import os
import uuid
from pathlib import Path

import pytest

import deploy_task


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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_project(project_dir, output_yaml):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev: " + output_yaml + "\n",
        encoding="utf-8",
    )
    (project_dir / "models").mkdir()
    (project_dir / "models" / "shop.yml").write_text(MODEL_YML, encoding="utf-8")
    (project_dir / "fixtures").mkdir()
    (project_dir / "fixtures" / "shop.yml").write_text(FIXTURES_YML, encoding="utf-8")


def run_dmt(verb_args, project_dir):
    argv = list(verb_args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    return deploy_task.main(argv)


def count_duckdb(db_path, table):
    import duckdb

    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        return con.execute("SELECT COUNT(*) FROM main." + table).fetchall()[0][0]
    finally:
        con.close()


def count_postgres(dsn, schema, table):
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as con:
        with con.cursor() as cur:
            cur.execute('SELECT COUNT(*) FROM "' + schema + '".' + table)
            return cur.fetchone()[0]


def drop_postgres_schema(dsn, schema):
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as con:
        with con.cursor() as cur:
            cur.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


def read_fixture_results(project_dir):
    path = Path(project_dir) / "target" / "run_results.json"
    assert path.is_file(), "run_results.json was not written"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {field(r, "name"): r for r in field(data, "results")}


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_ri_003_fixtures_pass_on_duckdb_and_postgres(adapter, tmp_path, capfd):
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    dsn = None
    schema = None
    if adapter == "duckdb":
        db_path = project_dir / "dev.duckdb"
        output = "{type: duckdb, path: " + json.dumps(str(db_path)) + ", schema: main}"
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        schema = "dmt_cs_ri_003_" + uuid.uuid4().hex[:12]
        output = (
            "{type: postgres, dsn: "
            + json.dumps(dsn)
            + ", schema: "
            + json.dumps(schema)
            + "}"
        )

    write_project(project_dir, output)

    try:
        apply_code = run_dmt(["apply"], project_dir)
        apply_out = capfd.readouterr()
        assert apply_code == 0, (
            "dmt apply failed: " + apply_out.out + apply_out.err
        )

        code = run_dmt(["test", "--fixtures"], project_dir)
        captured = capfd.readouterr()
        output_text = captured.out + captured.err

        assert code == 0, output_text
        assert "Fixtures: 3 passed, 0 failed, 0 errored" in output_text, output_text

        results = read_fixture_results(project_dir)
        for name in ("one_customer", "orphan_order", "negative_amount"):
            assert name in results, (name, list(results))
            assert field(results[name], "status") == "pass", results[name]

        orphan_outcome = field(results["orphan_order"], "outcome")
        if adapter == "postgres":
            assert orphan_outcome == "rejected", results["orphan_order"]
        else:
            assert orphan_outcome == "caught", results["orphan_order"]

        if adapter == "duckdb":
            assert count_duckdb(db_path, "orders") == 0
            assert count_duckdb(db_path, "customer") == 0
        else:
            assert count_postgres(dsn, schema, "orders") == 0
            assert count_postgres(dsn, schema, "customer") == 0
    finally:
        if adapter == "postgres" and dsn and schema:
            drop_postgres_schema(dsn, schema)