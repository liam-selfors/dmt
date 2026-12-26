# hotdocs-criterion: sha256:6b75b83a73d4d2119f31bf7b2746c6354648a624b39b4d395f41dcf3cd405def
import json
import os
import re

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
)


def _write_project(project_dir):
    db_path = os.path.join(project_dir, "dev.duckdb")
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + json.dumps(db_path) + "\n"
            "      schema: main\n"
        )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as fh:
        fh.write(MODEL_YAML)
    return db_path


def _common(project_dir):
    return ["--project-dir", project_dir, "--profiles-dir", project_dir]


def test_cs_ri_001_duckdb_orphan_order_fails_foreign_key_test(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path)
    db_path = _write_project(project_dir)

    rc = deploy_task.main(["apply"] + _common(project_dir))
    applied_out = capsys.readouterr()
    assert rc == 0, applied_out.out + applied_out.err

    con = duckdb.connect(db_path)
    try:
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 99)")
    finally:
        con.close()

    rc = deploy_task.main(["test"] + _common(project_dir))
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert rc == 1, output

    results_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(results_path), output
    with open(results_path) as fh:
        run_results = json.load(fh)
    assert field(run_results, "command") == "test"
    assert field(run_results, "status") == "fail"

    results = field(run_results, "results")
    fk_failures = [
        r for r in results
        if field(r, "kind") == "foreign_key"
        and field(r, "unique_id") == "entity.shop.orders"
        and field(r, "status") == "fail"
    ]
    assert len(fk_failures) == 1, results
    fk = fk_failures[0]
    assert field(fk, "mode") == "test"
    assert field(fk, "failures") == 1

    constraint = field(fk, "constraint")
    name = field(fk, "name")
    assert constraint, fk
    assert constraint in output or name in output, output

    mentioning = [
        line for line in output.splitlines()
        if constraint in line or name in line
    ]
    assert mentioning, output
    assert any(re.search(r"(?<![\w.])1(?![\w.])", line) for line in mentioning), output