# hotdocs-criterion: sha256:1d8ac98aedf2b5d3a07f0ac3e6c6d82aa865bc1811f48771cf00d45c6594869f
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


def _build_project(project_dir, db_path):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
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
        + "        references: " + json.dumps("ref('customer')") + "\n",
    )


def test_ac_dtask_007_failing_foreign_key_test(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = str(tmp_path / "proj")
    db_path = str(tmp_path / "dev.duckdb")
    _build_project(project_dir, db_path)
    monkeypatch.chdir(project_dir)

    rc_apply = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    assert rc_apply == 0, capsys.readouterr()

    con = duckdb.connect(database=db_path, read_only=False)
    try:
        con.execute("INSERT INTO main.customer (customer_id) VALUES (1)")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (10, 1)")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (11, 99)")
    finally:
        con.close()

    capsys.readouterr()
    rc = deploy_task.main(
        ["test", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    out = capsys.readouterr().out

    assert rc == 1, out
    lines = [line.strip() for line in out.splitlines()]
    fail_lines = [
        line for line in lines
        if line.startswith("FAIL foreign_key__orders__fk_orders_customer")
    ]
    assert fail_lines, out
    assert "(1 violating rows)" in fail_lines[0], out

    results_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(results_path)
    with open(results_path, encoding="utf-8") as fh:
        data = json.load(fh)
    assert field(data, "command") == "test"
    assert field(data, "status") == "fail"