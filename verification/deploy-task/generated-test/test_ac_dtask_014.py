# hotdocs-criterion: sha256:0bd59762b6831fbb96f61a7451d07a6a368e60dd3c67026b3d6ed7165462dc88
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


def _build_project(project_dir):
    db_path = os.path.join(project_dir, "dev.duckdb")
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
        + "      - name: customer_name\n"
        + "        type: string\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "      - name: amount\n"
        + "        type: integer\n"
        + "    foreign_keys:\n"
        + "      - name: fk_orders_customer\n"
        + "        columns: [customer_id]\n"
        + "        references: ref('customer')\n"
        + "        enforcement: test\n",
    )
    return db_path


def _result_lines(out):
    return [
        line.strip()
        for line in out.splitlines()
        if line.strip().startswith(("PASS ", "FAIL ", "ERROR "))
    ]


def _read_run_results(project_dir):
    with open(os.path.join(project_dir, "target", "run_results.json"), encoding="utf-8") as fh:
        return json.load(fh)


def test_ac_dtask_014_test_default_all_and_select(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    monkeypatch.chdir(project_dir)
    db_path = _build_project(project_dir)

    # Apply the project, then insert an orphan orders row.
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    capsys.readouterr()
    assert rc == 0

    con = duckdb.connect(db_path)
    try:
        con.execute("INSERT INTO main.customer (customer_id, customer_name) VALUES (1, 'a')")
        con.execute("INSERT INTO main.orders (order_id, customer_id, amount) VALUES (10, 99, 5)")
    finally:
        con.close()

    # 1. Default: only non-native constraints are tested.
    rc1 = deploy_task.main(["test", "--project-dir", project_dir])
    out1 = capsys.readouterr().out
    lines1 = _result_lines(out1)
    assert len(lines1) == 1, out1
    assert lines1[0].startswith("FAIL "), out1
    assert lines1[0] == "FAIL foreign_key__orders__fk_orders_customer (1 violating rows)", out1
    assert "Tests: 0 passed, 1 failed, 0 errored" in [l.strip() for l in out1.splitlines()], out1
    assert rc1 == 1
    rr1 = _read_run_results(project_dir)
    assert rr1["command"] == "test"
    assert rr1["status"] == "fail"
    elapsed = rr1["elapsed_seconds"]
    assert isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool)
    assert 0 <= elapsed <= 600

    # 2. --all: native constraints and NOT NULL columns as well.
    rc2 = deploy_task.main(["test", "--project-dir", project_dir, "--all"])
    out2 = capsys.readouterr().out
    lines2 = _result_lines(out2)
    assert rc2 == 1
    assert "Tests: 5 passed, 1 failed, 0 errored" in [l.strip() for l in out2.splitlines()], out2
    assert "PASS not_null__customer__customer_id" in lines2, out2
    assert "PASS primary_key__orders__pk_orders" in lines2, out2
    assert "FAIL foreign_key__orders__fk_orders_customer (1 violating rows)" in lines2, out2
    rr2 = _read_run_results(project_dir)
    assert rr2["status"] == "fail"

    # 3. -s customer: nothing non-native to test.
    rc3 = deploy_task.main(["test", "--project-dir", project_dir, "-s", "customer"])
    out3 = capsys.readouterr().out
    assert rc3 == 0
    assert "Tests: 0 passed, 0 failed, 0 errored" in [l.strip() for l in out3.splitlines()], out3
    assert _result_lines(out3) == [], out3
    rr3 = _read_run_results(project_dir)
    assert rr3["status"] == "pass"