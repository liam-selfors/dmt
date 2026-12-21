# hotdocs-criterion: sha256:aaf5dd93488a3f496efd440cc58914207eb3486783ab0ff23e4d89bce2fb3554
"""CS-RI-001: on duckdb a foreign key resolves to enforcement "test" by
default, so an orphan row in orders is reported by "dmt test", which exits 1
and names the foreign key with 1 violating row."""

import json
import os

import duckdb

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(project_dir):
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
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


def run(verb, project_dir, capsys, *extra):
    capsys.readouterr()
    code = deploy_task.main(
        [verb, *extra, "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    out = capsys.readouterr()
    return code, out.out + out.err


def test_cs_ri_001_orphan_order_fails_dmt_test(tmp_path, capsys):
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = make_project(project_dir)

    code, output = run("apply", project_dir, capsys)
    assert code == 0, output

    con = duckdb.connect(db_path)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (2, 99)")
    finally:
        con.close()

    code, output = run("test", project_dir, capsys)
    assert code == 1, output

    results_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(results_path), output
    with open(results_path, encoding="utf-8") as fh:
        run_results = json.load(fh)

    assert field(run_results, "command") == "test"
    assert field(run_results, "status") == "fail"

    failing = [r for r in field(run_results, "results") if field(r, "status") != "pass"]
    assert len(failing) == 1, failing
    failed = failing[0]
    assert field(failed, "status") == "fail"
    assert field(failed, "kind") == "foreign_key"
    assert field(failed, "unique_id") == "entity.shop.orders"
    assert field(failed, "mode") == "test"
    assert field(failed, "failures") == 1

    constraint = field(failed, "constraint")
    assert isinstance(constraint, str) and constraint
    assert constraint in output, output
    assert field(failed, "name") in output or constraint in output
    assert "1" in output