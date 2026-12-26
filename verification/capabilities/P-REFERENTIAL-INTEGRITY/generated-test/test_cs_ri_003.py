# hotdocs-criterion: sha256:ff89ae1d398c6913677faf4a09a44a99f599449f35642ab75e824a3c3af55621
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


def write_project(project_dir, output_yaml):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n" + output_yaml
    )
    (project_dir / "models").mkdir(exist_ok=True)
    (project_dir / "models" / "shop.yml").write_text(MODEL_YML)
    (project_dir / "fixtures").mkdir(exist_ok=True)
    (project_dir / "fixtures" / "shop.yml").write_text(FIXTURES_YML)


def run(verb_args, project_dir):
    argv = list(verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    return deploy_task.main(argv)


def check_run(project_dir, capsys, expected_orphan_outcome):
    rc = run(["apply"], project_dir)
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    rc = run(["test", "--fixtures"], project_dir)
    out = capsys.readouterr()
    text = out.out + out.err
    assert rc == 0, text
    assert "Fixtures: 3 passed, 0 failed, 0 errored" in text, text

    rr_path = project_dir / "target" / "run_results.json"
    assert rr_path.is_file(), text
    rr = json.loads(rr_path.read_text())
    results = {field(r, "name"): r for r in field(rr, "results")}
    assert set(results) >= {"one_customer", "orphan_order", "negative_amount"}
    for name in ("one_customer", "orphan_order", "negative_amount"):
        assert field(results[name], "status") == "pass", results[name]
    assert field(results["one_customer"], "outcome") == "accepted"
    assert field(results["orphan_order"], "outcome") == expected_orphan_outcome, results["orphan_order"]
    assert field(results["negative_amount"], "outcome") in ("rejected", "caught")
    return text


def test_cs_ri_003_duckdb(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "proj"
    db_path = str((project_dir / "dev.duckdb").resolve()) if project_dir.exists() else str(project_dir.resolve() / "dev.duckdb")
    output = (
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    write_project(project_dir, output)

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
    schema = "dmt_ri003_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "proj"
    output = (
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
    )
    write_project(project_dir, output)

    try:
        check_run(project_dir, capsys, "rejected")

        with psycopg.connect(dsn, autocommit=True) as con:
            for table in ("customer", "orders"):
                cur = con.execute('SELECT COUNT(*) FROM "' + schema + '"."' + table + '"')
                assert cur.fetchone()[0] == 0, table
    finally:
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')