# hotdocs-criterion: sha256:604f48c2260ef90b9a88a867202fc706288dabe35b6c062c07c0550230e082a2
import json
from pathlib import Path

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
    "      - name: name\n"
    "        type: string\n"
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
    "        references: \"ref('customer')\"\n"
    "        enforcement: test\n"
)


def _write_project(root):
    project = root / "proj"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n"
    )
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YAML)
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    return project, db_path


def _test_lines(text):
    return [
        line
        for line in text.splitlines()
        if line.startswith("PASS ") or line.startswith("FAIL ") or line.startswith("ERROR ")
    ]


def _run(capsys, argv):
    capsys.readouterr()
    rc = deploy_task.main(argv)
    captured = capsys.readouterr()
    return rc, captured.out + "\n" + captured.err


def _read_results(project):
    path = Path(project) / "target" / "run_results.json"
    assert path.is_file()
    return json.loads(path.read_text())


def test_ac_dtask_014(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    project, db_path = _write_project(tmp_path)
    monkeypatch.chdir(tmp_path)
    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    # Given: the applied project with an orphan orders row
    rc, out = _run(capsys, ["apply"] + common)
    assert rc == 0, out

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (customer_id, name) VALUES (1, 'a')")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (10, 1)")
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (11, 99)")
    finally:
        con.close()

    # First: default test run
    rc1, out1 = _run(capsys, ["test"] + common)
    lines1 = _test_lines(out1)
    assert len(lines1) == 1, out1
    assert lines1[0] == "FAIL foreign_key__orders__fk_orders_customer (1 violating rows)", out1
    assert "Tests: 0 passed, 1 failed, 0 errored" in out1
    assert rc1 == 1
    rr1 = _read_results(project)
    elapsed = rr1["elapsed_seconds"]
    assert isinstance(elapsed, (int, float))
    assert 0 <= elapsed <= 600
    assert rr1["status"] == "fail"

    # Second: --all
    rc2, out2 = _run(capsys, ["test"] + common + ["--all"])
    assert rc2 == 1, out2
    assert "Tests: 5 passed, 1 failed, 0 errored" in out2
    lines2 = _test_lines(out2)
    assert len(lines2) == 6, out2
    assert "PASS not_null__customer__customer_id" in lines2, out2
    assert "PASS primary_key__orders__pk_orders" in lines2, out2
    assert "FAIL foreign_key__orders__fk_orders_customer (1 violating rows)" in lines2, out2

    # Third: -s customer
    rc3, out3 = _run(capsys, ["test"] + common + ["-s", "customer"])
    assert rc3 == 0, out3
    assert "Tests: 0 passed, 0 failed, 0 errored" in out3
    assert _test_lines(out3) == [], out3
    rr3 = _read_results(project)
    assert rr3["status"] == "pass"