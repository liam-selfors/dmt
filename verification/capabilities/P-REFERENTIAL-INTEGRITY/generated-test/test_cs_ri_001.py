# hotdocs-criterion: sha256:abbd4bd18e1e79adfb7149da52ae7f761aaab607297de7ea1850baec1a54114d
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
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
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
        "        references: \"ref('customer')\"\n",
    )
    return db_path


def _run(verb_args, project_dir):
    argv = list(verb_args) + [
        "--project-dir",
        project_dir,
        "--profiles-dir",
        project_dir,
    ]
    return deploy_task.main(argv)


def test_cs_ri_001_fk_test_reports_orphan_on_duckdb(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = _make_project(project_dir)
    monkeypatch.chdir(project_dir)

    rc_apply = _run(["apply"], project_dir)
    apply_out = capsys.readouterr()
    assert rc_apply == 0, "apply failed:\n" + apply_out.out + "\n" + apply_out.err

    con = duckdb.connect(database=db_path, read_only=False)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 99)")
    finally:
        con.close()

    rc_test = _run(["test"], project_dir)
    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    assert rc_test == 1, "dmt test output:\n" + output

    results_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(results_path), "run_results.json not written"
    with open(results_path, encoding="utf-8") as fh:
        run_results = json.load(fh)

    assert field(run_results, "command") == "test"
    assert field(run_results, "status") == "fail"

    failing = [r for r in field(run_results, "results") if field(r, "status") != "pass"]
    assert len(failing) == 1, "expected exactly one failing test: " + repr(failing)
    fk_result = failing[0]
    assert field(fk_result, "kind") == "foreign_key"
    assert field(fk_result, "status") == "fail"
    assert field(fk_result, "failures") == 1
    assert field(fk_result, "unique_id") == "entity.shop.orders"
    assert field(fk_result, "mode") == "test"

    constraint = field(fk_result, "constraint")
    test_name = field(fk_result, "name")
    assert constraint and constraint in test_name

    # The output names the failing foreign key test and reports 1 violating row.
    assert test_name in output, "failing test name not in output:\n" + output
    lines_with_name = [line for line in output.splitlines() if test_name in line]
    assert any("1" in line.replace(test_name, "") for line in lines_with_name), (
        "no violating-row count of 1 reported for " + test_name + ":\n" + output
    )