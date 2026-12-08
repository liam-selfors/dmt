# hotdocs-criterion: sha256:32561789202507d809b5326d726836212597430c26d49a4085505146749477df
import json
import re

import duckdb
import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_project(project_dir):
    db_path = str(project_dir / "dev.duckdb")
    write(
        project_dir / "dmt_project.yml",
        "name: shop\n" + "config-version: 1\n",
    )
    write(
        project_dir / "profiles.yml",
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n",
    )
    write(
        project_dir / "models" / "shop.yml",
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: \"ref('customer')\"\n",
    )
    return db_path


def run(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    return deploy_task.main(argv)


def test_cs_ri_001_orphan_order_fails_fk_integrity_test(tmp_path, capsys):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    db_path = build_project(project_dir)

    apply_code = run("apply", project_dir)
    apply_out = capsys.readouterr()
    assert apply_code == 0, apply_out.out + apply_out.err

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (2, 99)")
    finally:
        con.close()

    code = run("test", project_dir)
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert code == 1, output

    run_results_path = project_dir / "target" / "run_results.json"
    assert run_results_path.is_file(), output
    run_results = json.loads(run_results_path.read_text(encoding="utf-8"))
    assert field(run_results, "command") == "test"
    assert field(run_results, "status") == "fail"

    results = field(run_results, "results")
    failing = [r for r in results if field(r, "status") != "pass"]
    assert len(failing) == 1, failing
    fk = failing[0]
    assert field(fk, "status") == "fail"
    assert field(fk, "kind") == "foreign_key"
    assert field(fk, "unique_id") == "entity.shop.orders"
    assert field(fk, "mode") == "test"
    assert field(fk, "failures") == 1

    fk_name = field(fk, "constraint")
    test_name = field(fk, "name")
    assert fk_name, fk
    assert fk_name in test_name

    # The output names the failing foreign key and reports 1 violating row.
    assert fk_name in output, output
    assert re.search(r"(?<![\w.])1(?![\w.])", output), output