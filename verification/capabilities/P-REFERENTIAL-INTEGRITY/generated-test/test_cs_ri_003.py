# hotdocs-criterion: sha256:4e301931905b3b613c6462391930f4eafc0e5e69cc5f80b9400fa6b3ce12ce81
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
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n" + "".join("      " + line + "\n" for line in output_lines),
        encoding="utf-8",
    )
    (project_dir / "models").mkdir()
    (project_dir / "models" / "shop.yml").write_text(MODEL_YML, encoding="utf-8")
    (project_dir / "fixtures").mkdir()
    (project_dir / "fixtures" / "shop.yml").write_text(FIXTURES_YML, encoding="utf-8")


def run(verb_args, project_dir, capsys):
    capsys.readouterr()
    code = deploy_task.main(
        list(verb_args)
        + ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]
    )
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def check_run(project_dir, capsys, expected_orphan_outcome):
    code, out = run(["apply"], project_dir, capsys)
    assert code == 0, out

    code, out = run(["test", "--fixtures"], project_dir, capsys)
    assert code == 0, out
    assert "Fixtures: 3 passed, 0 failed, 0 errored" in out, out

    rr_path = Path(project_dir) / "target" / "run_results.json"
    assert rr_path.is_file()
    rr = json.loads(rr_path.read_text(encoding="utf-8"))
    results = {field(r, "name"): r for r in rr["results"]}
    assert set(results) >= {"one_customer", "orphan_order", "negative_amount"}
    for name in ("one_customer", "orphan_order", "negative_amount"):
        assert field(results[name], "status") == "pass", results[name]
    assert field(results["orphan_order"], "outcome") == expected_orphan_outcome, results[
        "orphan_order"
    ]


def test_cs_ri_003_duckdb(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    db_path = str(project_dir / "dev.duckdb")
    write_project(
        project_dir,
        ["type: duckdb", "path: " + repr(db_path), "schema: main"],
    )

    check_run(project_dir, capsys, "caught")

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        for table in ("customer", "orders"):
            count = con.execute("SELECT COUNT(*) FROM main." + table).fetchone()[0]
            assert count == 0, table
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
    write_project(
        project_dir,
        ["type: postgres", "dsn: " + repr(dsn), "schema: " + repr(schema)],
    )
    try:
        check_run(project_dir, capsys, "rejected")

        with psycopg.connect(dsn, autocommit=True) as con:
            for table in ("customer", "orders"):
                cur = con.execute("SELECT COUNT(*) FROM " + schema + "." + table)
                assert cur.fetchone()[0] == 0, table
    finally:
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")