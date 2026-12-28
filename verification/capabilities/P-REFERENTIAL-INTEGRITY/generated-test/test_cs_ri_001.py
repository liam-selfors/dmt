# hotdocs-criterion: sha256:3ad688469a7ebf2bf498814964154308f046635a8df7ad2f2c3a6e8fe4812634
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


def _build_project(project_dir):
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
        "        references: " + repr("ref('customer')") + "\n",
    )
    return db_path


def _run(verb_args, project_dir, capsys):
    capsys.readouterr()
    argv = list(verb_args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def test_cs_ri_001_orphan_row_fails_fk_integrity_test(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    db_path = _build_project(project_dir)

    code, out = _run(["apply"], project_dir, capsys)
    assert code == 0, out

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 99)")
    finally:
        con.close()

    code, out = _run(["test"], project_dir, capsys)
    assert code == 1, out

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path), out
    with open(rr_path, encoding="utf-8") as fh:
        run_results = json.load(fh)
    assert field(run_results, "status") == "fail"
    results = field(run_results, "results")
    failing = [r for r in results if field(r, "status") != "pass"]
    assert len(failing) == 1, results
    bad = failing[0]
    assert field(bad, "kind") == "foreign_key"
    assert field(bad, "status") == "fail"
    assert field(bad, "failures") == 1
    assert field(bad, "unique_id") == "entity.shop.orders"
    assert field(bad, "mode") == "test"

    constraint = field(bad, "constraint")
    assert constraint
    assert constraint in out or field(bad, "name") in out, out
    assert "1" in out