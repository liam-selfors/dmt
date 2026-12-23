# hotdocs-criterion: sha256:6cf3b6f0cb17654d814dfa6a6fdf2f6ded8a4eb86c6f543c8127c46c2d018399
"""CS-RI-003: constraint fixtures pass on duckdb and postgres; orphan_order is
rejected on postgres and caught on duckdb; both tables end up empty."""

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
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        + "".join("      " + line + "\n" for line in output_lines)
    )
    (project_dir / "profiles.yml").write_text(profiles)
    (project_dir / "models").mkdir()
    (project_dir / "models" / "shop.yml").write_text(MODEL_YML)
    (project_dir / "fixtures").mkdir()
    (project_dir / "fixtures" / "shop.yml").write_text(FIXTURES_YML)


def run(verb_args, project_dir):
    argv = list(verb_args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    return deploy_task.main(argv)


def duckdb_counts(db_path, schema):
    import duckdb

    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        counts = {}
        for table in ("customer", "orders"):
            counts[table] = con.execute(
                "SELECT COUNT(*) FROM " + schema + "." + table
            ).fetchall()[0][0]
        return counts
    finally:
        con.close()


def postgres_counts(dsn, schema):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as con:
        counts = {}
        for table in ("customer", "orders"):
            cur = con.execute('SELECT COUNT(*) FROM "' + schema + '"."' + table + '"')
            counts[table] = cur.fetchone()[0]
        return counts


def postgres_drop_schema(dsn, schema):
    try:
        import psycopg
    except ImportError:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


def check_fixture_run(project_dir, capfd, expected_orphan_outcome):
    capfd.readouterr()
    code = run(["test", "--fixtures"], project_dir)
    out, err = capfd.readouterr()
    output = out + err
    assert code == 0, output
    assert "Fixtures: 3 passed, 0 failed, 0 errored" in output, output

    results_path = Path(project_dir) / "target" / "run_results.json"
    assert results_path.is_file(), output
    data = json.loads(results_path.read_text())
    by_name = {field(r, "name"): r for r in field(data, "results")}
    assert set(by_name) == {"one_customer", "orphan_order", "negative_amount"}
    for name, r in by_name.items():
        assert field(r, "status") == "pass", (name, r)
    assert field(by_name["one_customer"], "outcome") == "accepted"
    assert field(by_name["orphan_order"], "outcome") == expected_orphan_outcome, by_name[
        "orphan_order"
    ]
    assert field(by_name["negative_amount"], "outcome") in ("rejected", "caught")
    return output


def test_cs_ri_003_duckdb(tmp_path, capfd):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = project_dir / "dev.duckdb"
    write_project(
        project_dir,
        [
            "type: duckdb",
            "path: " + repr(str(db_path)),
            "schema: main",
        ],
    )

    code = run(["apply"], project_dir)
    out, err = capfd.readouterr()
    assert code == 0, out + err

    check_fixture_run(project_dir, capfd, "caught")

    counts = duckdb_counts(db_path, "main")
    assert counts == {"customer": 0, "orders": 0}, counts


def test_cs_ri_003_postgres(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    pytest.importorskip("psycopg")

    schema = "dmt_cs_ri_003_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    write_project(
        project_dir,
        [
            "type: postgres",
            "dsn: " + repr(dsn),
            "schema: " + schema,
        ],
    )

    try:
        code = run(["apply"], project_dir)
        out, err = capfd.readouterr()
        assert code == 0, out + err

        check_fixture_run(project_dir, capfd, "rejected")

        counts = postgres_counts(dsn, schema)
        assert counts == {"customer": 0, "orders": 0}, counts
    finally:
        postgres_drop_schema(dsn, schema)