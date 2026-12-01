# hotdocs-criterion: sha256:7a8bde52d3d107bd175d5d8d819678f743957af1dd1937328a000f2e911e1e61
"""AC-DTASK-007: `dmt test` reports a failing foreign-key integrity test on duckdb.

Given an applied duckdb project where orders references customer (duckdb
resolves the foreign key to test) and a row in orders whose customer_id has
no customer row, `main(["test", "--project-dir", dir])` returns 1, prints a
FAIL line for foreign_key__orders__fk_orders_customer with
"(1 violating rows)", and run_results.json has command test and status fail.
"""

import json
from pathlib import Path

import pytest

import deploy_task

duckdb = pytest.importorskip("duckdb")


TEST_NAME = "foreign_key__orders__fk_orders_customer"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _yaml_str(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(str(value))


def _write_project(project_dir, db_path):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n"
        "profile: shop\n",
        encoding="utf-8",
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + _yaml_str(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_name\n"
        "        type: string\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: ref('customer')\n",
        encoding="utf-8",
    )


def test_ac_dtask_007_fk_violation_fails_test_run(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    project_dir = tmp_path / "proj"
    db_path = (tmp_path / "dev.duckdb").resolve()
    _write_project(project_dir, db_path)
    pdir = str(project_dir)

    # Given an applied duckdb project.
    rc_apply = deploy_task.main(
        ["apply", "--project-dir", pdir, "--profiles-dir", pdir]
    )
    capsys.readouterr()
    assert rc_apply == 0, "apply must succeed to set up the criterion's precondition"

    # And a row in orders whose customer_id has no customer row.
    con = duckdb.connect(database=str(db_path))
    try:
        con.execute("INSERT INTO main.customer (customer_id, customer_name) VALUES (1, 'Ada')")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (10, 1)")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (11, 999)")
    finally:
        con.close()

    # When main(["test", "--project-dir", dir]) runs.
    rc = deploy_task.main(["test", "--project-dir", pdir, "--profiles-dir", pdir])
    out = capsys.readouterr().out

    # Then it returns 1.
    assert rc == 1, out

    # It prints a FAIL line for the FK test with "(1 violating rows)".
    fail_lines = [
        line.strip()
        for line in out.splitlines()
        if line.strip().startswith("FAIL " + TEST_NAME)
    ]
    assert fail_lines, "no FAIL line for " + TEST_NAME + " in output:\n" + out
    assert any("(1 violating rows)" in line for line in fail_lines), out
    assert any(
        line == "FAIL " + TEST_NAME + " (1 violating rows)" for line in fail_lines
    ), out

    # And run_results.json has command test and status fail.
    results_path = project_dir / "target" / "run_results.json"
    assert results_path.is_file(), "run_results.json was not written"
    data = json.loads(results_path.read_text(encoding="utf-8"))
    assert field(data, "command") == "test"
    assert field(data, "status") == "fail"

    results = field(data, "results")
    fk_results = [r for r in results if field(r, "name") == TEST_NAME]
    assert len(fk_results) == 1
    assert field(fk_results[0], "status") == "fail"
    assert field(fk_results[0], "failures") == 1