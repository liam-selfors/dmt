# hotdocs-criterion: sha256:a911a54c177f3512e196bebf9cc94d1e227ea732244a0a654d99951d21511772
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(tmp_path):
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir, exist_ok=True)
    db_path = str(tmp_path / "proj" / "dev.duckdb")

    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: " + repr("ref('customer')") + "\n",
    )
    return project_dir, db_path


def test_dmt_test_reports_failing_foreign_key(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir, db_path = _build_project(tmp_path)

    rc_apply = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    assert rc_apply == 0
    capsys.readouterr()

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (customer_id) VALUES (1)")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (10, 1)")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (11, 99)")
    finally:
        con.close()

    rc = deploy_task.main(
        ["test", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    out = capsys.readouterr().out

    assert rc == 1
    fail_lines = [
        line
        for line in out.splitlines()
        if line.strip().startswith("FAIL foreign_key__orders__fk_orders_customer")
    ]
    assert fail_lines, out
    assert "(1 violating rows)" in fail_lines[0]

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path, encoding="utf-8") as fh:
        rr = json.load(fh)
    assert rr["command"] == "test"
    assert rr["status"] == "fail"