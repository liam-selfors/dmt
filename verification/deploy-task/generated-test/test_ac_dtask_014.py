# hotdocs-criterion: sha256:437837a7aba518780a6f5d45a882ba201e01fc8d584dd04f42807c503c1efa1e
"""AC-DTASK-014: `dmt test` default, `--all` and `-s customer` on an applied
project whose orders table holds one orphan row (R-DTASK-006)."""

import json
import os

import pytest

import deploy_task


duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: name\n"
    "        type: string\n"
    "        nullable: false\n"
    "  - name: orders\n"
    "    primary_key: [order_id]\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "      - name: customer_id\n"
    "        type: integer\n"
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
    lines = [line.strip() for line in out.splitlines()]
    return [
        line for line in lines
        if line.startswith("PASS ") or line.startswith("FAIL ") or line.startswith("ERROR ")
    ]


def _lines(out):
    return [line.strip() for line in out.splitlines()]


def _run_results(project_dir):
    with open(os.path.join(project_dir, "target", "run_results.json"), encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture
def applied_project(tmp_path, monkeypatch):
    project_dir = str(tmp_path / "shop")
    db_path = str(tmp_path / "shop.duckdb")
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
    _write(os.path.join(project_dir, "models", "shop.yml"), MODEL)

    monkeypatch.setenv("DMT_PROFILES_DIR", project_dir)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    assert rc == 0

    con = duckdb.connect(db_path)
    try:
        con.execute("INSERT INTO main.customer (customer_id, name) VALUES (1, 'alice')")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (10, 1)")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (11, 99)")
    finally:
        con.close()
    return project_dir


def test_dmt_test_default_all_and_select(applied_project, capsys):
    project_dir = applied_project
    capsys.readouterr()

    # 1. default run: only the test-mode foreign key, which fails
    rc1 = deploy_task.main(["test", "--project-dir", project_dir])
    out1 = capsys.readouterr().out
    tests1 = _test_lines(out1)
    assert len(tests1) == 1, out1
    assert tests1[0] == "FAIL foreign_key__orders__fk_orders_customer (1 violating rows)", out1
    assert "Tests: 0 passed, 1 failed, 0 errored" in _lines(out1), out1
    assert rc1 == 1
    rr1 = _run_results(project_dir)
    elapsed = rr1["elapsed_seconds"]
    assert isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool)
    assert 0 <= elapsed <= 600

    # 2. --all: native constraints and NOT NULL columns too
    rc2 = deploy_task.main(["test", "--project-dir", project_dir, "--all"])
    out2 = capsys.readouterr().out
    assert rc2 == 1
    lines2 = _lines(out2)
    assert "Tests: 5 passed, 1 failed, 0 errored" in lines2, out2
    assert "PASS not_null__customer__customer_id" in lines2, out2
    assert "PASS primary_key__orders__pk_orders" in lines2, out2

    # 3. -s customer: nothing to test by default
    rc3 = deploy_task.main(["test", "--project-dir", project_dir, "-s", "customer"])
    out3 = capsys.readouterr().out
    assert rc3 == 0
    assert "Tests: 0 passed, 0 failed, 0 errored" in _lines(out3), out3
    rr3 = _run_results(project_dir)
    assert rr3["status"] == "pass"