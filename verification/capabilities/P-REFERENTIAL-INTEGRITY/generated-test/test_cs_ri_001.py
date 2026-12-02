# hotdocs-criterion: sha256:d558217594ed56c35b18ab569ef65e73794107b61295ea638ebf06c0ada8b8d9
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
        "      path: " + json.dumps(db_path) + "\n"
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


def _run(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


def test_cs_ri_001_orphan_row_fails_generated_fk_test(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    db_path = _make_project(project_dir)

    rc = _run("apply", project_dir)
    apply_out = capsys.readouterr()
    assert rc == 0, apply_out.out + apply_out.err

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 1)")
        # The foreign key resolves to "test" on duckdb, so the orphan is accepted.
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (2, 99)")
    finally:
        con.close()

    rc = _run("test", project_dir)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert rc == 1, output

    results_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(results_path), output
    with open(results_path, encoding="utf-8") as fh:
        run_results = json.load(fh)

    assert field(run_results, "command") == "test"
    assert field(run_results, "status") == "fail"

    results = field(run_results, "results")
    fk_results = [r for r in results if field(r, "kind") == "foreign_key"]
    assert len(fk_results) == 1, results
    fk = fk_results[0]

    assert field(fk, "unique_id").endswith(".orders")
    assert field(fk, "mode") == "test"
    assert field(fk, "status") == "fail"
    assert field(fk, "failures") == 1

    failing = [r for r in results if field(r, "status") != "pass"]
    assert failing == [fk], failing

    constraint = field(fk, "constraint")
    test_name = field(fk, "name")
    assert constraint and constraint in test_name
    # The failing test names the foreign key in the command's output.
    assert constraint in output, output