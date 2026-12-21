# hotdocs-criterion: sha256:632c0c1d9f8b1df62f5bcfa33ce2a9b82e091b2213012ee99296f41094debad2
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: ref('customer')\n"
)


def _write_project(project_dir):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\n" + "config-version: 1\n" + "profile: shop\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + json.dumps(db_path) + "\n"
            "      schema: main\n"
            "      threads: 1\n"
        )
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as f:
        f.write(MODEL_YML)
    return db_path


def test_ac_dtask_007_fk_violation_fails_test(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    monkeypatch.chdir(project_dir)
    db_path = _write_project(project_dir)

    rc_apply = deploy_task.main(["apply", "--project-dir", project_dir])
    assert rc_apply == 0, capsys.readouterr()

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (customer_id) VALUES (1)")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (10, 1)")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (11, 99)")
    finally:
        con.close()

    capsys.readouterr()
    rc = deploy_task.main(["test", "--project-dir", project_dir])
    out = capsys.readouterr().out

    assert rc == 1, out

    fail_lines = [
        line for line in out.splitlines()
        if line.strip().startswith("FAIL foreign_key__orders__fk_orders_customer")
    ]
    assert fail_lines, out
    assert "(1 violating rows)" in fail_lines[0], out

    results_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(results_path)
    with open(results_path) as f:
        data = json.load(f)
    assert data["command"] == "test"
    assert data["status"] == "fail"
    names = {field(r, "name"): r for r in data["results"]}
    assert "foreign_key__orders__fk_orders_customer" in names
    fk = names["foreign_key__orders__fk_orders_customer"]
    assert field(fk, "status") == "fail"
    assert field(fk, "failures") == 1