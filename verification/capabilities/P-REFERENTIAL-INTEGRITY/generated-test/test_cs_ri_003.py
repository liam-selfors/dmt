# hotdocs-criterion: sha256:07ffebb2a82a3d67c807ec0292d08e87cc7365ade933be58e689abdb15b4d535
"""CS-RI-003: constraint fixtures pass on duckdb (caught) and postgres (rejected),
and leave both tables empty afterwards."""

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
    "      - {name: id, type: bigint, primary_key: true}\n"
    "  - name: orders\n"
    "    checks:\n"
    "      - {expression: " + repr("amount >= 0") + "}\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "      - {name: customer_id, type: bigint, references: " + repr("ref('customer')").replace("\"", "'") + "}\n"
    "      - {name: amount, type: " + repr("decimal(12,2)") + "}\n"
)

# repr("ref('customer')") is "ref('customer')" (double-quoted), which is valid YAML as-is;
# rebuild it explicitly in a YAML-safe form to avoid any quoting ambiguity.
MODEL_YML = MODEL_YML.replace(
    "references: " + repr("ref('customer')").replace("\"", "'"),
    "references: \"ref('customer')\"",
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
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev: " + output_yml + "\n"
    )
    (project_dir / "models").mkdir()
    (project_dir / "models" / "shop.yml").write_text(MODEL_YML)
    (project_dir / "fixtures").mkdir()
    (project_dir / "fixtures" / "shop.yml").write_text(FIXTURES_YML)


def run(verb_args, project_dir):
    d = str(project_dir)
    return deploy_task.main(list(verb_args) + ["--project-dir", d, "--profiles-dir", d])


def fixture_results(project_dir):
    path = project_dir / "target" / "run_results.json"
    assert path.is_file(), "dmt test --fixtures did not write target/run_results.json"
    data = json.loads(path.read_text())
    return {field(r, "name"): r for r in field(data, "results")}


def apply_and_run_fixtures(project_dir, capfd):
    rc = run(["apply"], project_dir)
    out = capfd.readouterr()
    assert rc == 0, "dmt apply failed:\n" + out.out + out.err

    rc = run(["test", "--fixtures"], project_dir)
    out = capfd.readouterr()
    text = out.out + out.err
    assert rc == 0, "dmt test --fixtures exited " + repr(rc) + ":\n" + text
    assert SUMMARY_LINE in text, text
    return text


def test_cs_ri_003_duckdb(tmp_path, capfd):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "proj"
    db_path = str(project_dir / "dev.duckdb")
    write_project(
        project_dir,
        "{type: duckdb, path: " + repr(db_path) + ", schema: main}",
    )

    apply_and_run_fixtures(project_dir, capfd)

    results = fixture_results(project_dir)
    assert set(results) >= {"one_customer", "orphan_order", "negative_amount"}
    for name in ("one_customer", "orphan_order", "negative_amount"):
        assert field(results[name], "status") == "pass", results[name]
    assert field(results["orphan_order"], "outcome") == "caught", results["orphan_order"]

    con = duckdb.connect(db_path)
    try:
        for table in ("orders", "customer"):
            count = con.execute("SELECT COUNT(*) FROM main." + table).fetchone()[0]
            assert count == 0, table + " has " + repr(count) + " rows after the fixture run"
    finally:
        con.close()


def test_cs_ri_003_postgres(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_ri_003_" + uuid.uuid4().hex[:10]
    project_dir = tmp_path / "proj"
    write_project(
        project_dir,
        "{type: postgres, dsn: " + repr(dsn) + ", schema: " + repr(schema) + "}",
    )

    try:
        apply_and_run_fixtures(project_dir, capfd)

        results = fixture_results(project_dir)
        assert set(results) >= {"one_customer", "orphan_order", "negative_amount"}
        for name in ("one_customer", "orphan_order", "negative_amount"):
            assert field(results[name], "status") == "pass", results[name]
        assert field(results["orphan_order"], "outcome") == "rejected", results["orphan_order"]

        with psycopg.connect(dsn, autocommit=True) as con:
            for table in ("orders", "customer"):
                cur = con.execute('SELECT COUNT(*) FROM "' + schema + '"."' + table + '"')
                count = cur.fetchone()[0]
                assert count == 0, table + " has " + repr(count) + " rows after the fixture run"
    finally:
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')