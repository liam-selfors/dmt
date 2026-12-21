# hotdocs-criterion: sha256:4325b24e9a1f9187857ffa0464cca32e21647cb25720602cc06558e505e20094
"""CS-RI-001: on duckdb a foreign key defaults to enforcement "test"; an orphan
row in orders makes "dmt test" exit 1, with the failing test naming the
foreign key and reporting 1 violating row."""

import json
import os
import re

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(project_dir):
    db_path = os.path.join(project_dir, "dev.duckdb")
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    write(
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


def run(verb_args, project_dir):
    argv = list(verb_args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    return deploy_task.main(argv)


def test_cs_ri_001_orphan_order_fails_foreign_key_test(tmp_path, capsys, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path)
    monkeypatch.chdir(project_dir)
    db_path = make_project(project_dir)

    code = run(["apply"], project_dir)
    applied = capsys.readouterr()
    assert code == 0, applied.out + applied.err

    con = duckdb.connect(database=db_path)
    try:
        rows = con.execute(
            "SELECT table_schema FROM information_schema.tables "
            "WHERE lower(table_name) = 'orders'"
        ).fetchall()
        assert rows, "orders table was not created by apply"
        schema = rows[0][0]
        con.execute(
            'INSERT INTO "' + schema + '"."orders" (id, customer_id) VALUES (1, 99)'
        )
    finally:
        con.close()

    code = run(["test"], project_dir)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == 1, output

    results_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(results_path), "run_results.json was not written"
    with open(results_path, encoding="utf-8") as fh:
        run_results = json.load(fh)

    assert field(run_results, "status") == "fail"
    results = field(run_results, "results")
    failing = [r for r in results if field(r, "status") != "pass"]
    assert len(failing) == 1, failing
    fk = failing[0]
    assert field(fk, "kind") == "foreign_key"
    assert field(fk, "status") == "fail"
    assert field(fk, "mode") == "test"
    assert field(fk, "unique_id").endswith(".orders")
    assert field(fk, "failures") == 1

    constraint = field(fk, "constraint")
    test_name = field(fk, "name")
    assert constraint and constraint in test_name
    assert constraint in output, output
    assert re.search(r"(?<![\w.])1(?![\w.])", output), output