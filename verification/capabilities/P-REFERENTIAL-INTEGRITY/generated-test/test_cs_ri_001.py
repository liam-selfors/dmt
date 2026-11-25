# hotdocs-criterion: sha256:29e49acb0312f7fd669d2dd525bc8656acfdc32c420164e17335f9e3f7f6afdb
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


def _make_project(project_dir):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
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
    _write(
        os.path.join(project_dir, "models", "customer.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n",
    )
    _write(
        os.path.join(project_dir, "models", "orders.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: \"ref('customer')\"\n",
    )
    return db_path


def _common(project_dir):
    return ["--project-dir", project_dir, "--profiles-dir", project_dir]


def test_cs_ri_001_orphan_reported_by_dmt_test(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    db_path = _make_project(project_dir)

    rc = deploy_task.main(["apply"] + _common(project_dir))
    apply_out = capsys.readouterr()
    assert rc == 0, apply_out.out + apply_out.err

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (2, 999999)")
    finally:
        con.close()

    rc = deploy_task.main(["test"] + _common(project_dir))
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert rc == 1, output

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path), output
    with open(rr_path, encoding="utf-8") as fh:
        run_results = json.load(fh)

    results = field(run_results, "results")
    fk_results = [r for r in results if field(r, "kind") == "foreign_key"]
    assert len(fk_results) == 1, results
    fk = fk_results[0]
    assert field(fk, "status") == "fail"
    assert field(fk, "failures") == 1
    assert field(fk, "mode") == "test"
    assert "orders" in field(fk, "unique_id")

    constraint = field(fk, "constraint")
    name = field(fk, "name")
    assert constraint
    assert constraint in output or name in output, output

    failing = [r for r in results if field(r, "status") != "pass"]
    assert failing == [fk], failing