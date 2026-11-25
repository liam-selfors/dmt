# hotdocs-criterion: sha256:615c104455efdead0a07abdd19d358d803f1686c9ae6366344f4979b3ce841ec
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YAML = (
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
    "        nullable: false\n"
    "    foreign_keys:\n"
    "      - columns: [customer_id]\n"
    "        references: ref('customer')\n"
    "        enforcement: test\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _test_lines(out):
    return [
        line for line in out.splitlines()
        if line.startswith("PASS ") or line.startswith("FAIL ") or line.startswith("ERROR ")
    ]


def _run_results(project_dir):
    with open(os.path.join(project_dir, "target", "run_results.json"), encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture
def applied_project(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\nprofile: shop\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    _write(os.path.join(project_dir, "models", "shop.yml"), MODEL_YAML)

    rc = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (customer_id) VALUES (1)")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (10, 1)")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (11, 999)")
    finally:
        con.close()
    return project_dir


def test_ac_dtask_014_test_selection_and_all(applied_project, capsys):
    project_dir = applied_project
    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    # First: default selection, only non-native constraints are tested.
    rc1 = deploy_task.main(["test"] + common)
    out1 = capsys.readouterr().out
    lines1 = _test_lines(out1)
    assert len(lines1) == 1, out1
    assert lines1[0].startswith("FAIL "), out1
    assert "(1 violating rows)" in lines1[0], out1
    assert "Tests: 0 passed, 1 failed, 0 errored" in out1
    assert rc1 == 1
    rr1 = _run_results(project_dir)
    elapsed = rr1["elapsed_seconds"]
    assert isinstance(elapsed, (int, float))
    assert 0 <= elapsed <= 600
    assert rr1["status"] == "fail"

    # Second: --all includes natively enforced constraints.
    rc2 = deploy_task.main(["test"] + common + ["--all"])
    out2 = capsys.readouterr().out
    assert rc2 == 1, out2
    assert "Tests: 5 passed, 1 failed, 0 errored" in out2
    lines2 = _test_lines(out2)
    assert "PASS not_null__customer__customer_id" in lines2, out2
    assert "PASS primary_key__orders__pk_orders" in lines2, out2
    assert len(lines2) == 6, out2

    # Third: selecting only customer leaves no non-native tests.
    rc3 = deploy_task.main(["test"] + common + ["-s", "customer"])
    out3 = capsys.readouterr().out
    assert rc3 == 0, out3
    assert "Tests: 0 passed, 0 failed, 0 errored" in out3
    assert _test_lines(out3) == []
    rr3 = _run_results(project_dir)
    assert rr3["status"] == "pass"