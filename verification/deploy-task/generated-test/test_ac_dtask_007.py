# hotdocs-criterion: sha256:fd35d88fafe7d80fa79ea162353493a59c909319638b30acf740f1627d9c3b30
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def build_project(project_dir):
    db_path = os.path.join(project_dir, "dev.duckdb")
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
    )
    write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "        references: " + repr("ref('customer')") + "\n",
    )
    return db_path


def test_ac_dtask_007_failing_foreign_key_test(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    db_path = build_project(project_dir)

    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    rc = deploy_task.main(["apply"] + common)
    applied = capsys.readouterr()
    assert rc == 0, "apply failed:\n" + applied.out + "\n" + applied.err

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (1, 999)")
    finally:
        con.close()

    rc = deploy_task.main(["test"] + common)
    out = capsys.readouterr()

    assert rc == 1, "test output:\n" + out.out + "\n" + out.err
    lines = out.out.splitlines()
    expected = "FAIL foreign_key__orders__fk_orders_customer (1 violating rows)"
    assert any(line.strip() == expected for line in lines), out.out

    results_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(results_path)
    with open(results_path, encoding="utf-8") as fh:
        run_results = json.load(fh)
    assert field(run_results, "command") == "test"
    assert field(run_results, "status") == "fail"