# hotdocs-criterion: sha256:8d51c29054336cefec18e8ab672336d04bc6749e1f952db7406a76841191ea7a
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
    return deploy_task.main(
        list(verb_args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    )


def test_cs_ri_001_duckdb_fk_test_reports_orphan(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = _make_project(project_dir)

    rc = _run(["apply"], project_dir)
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 99)")
        con.commit() if hasattr(con, "commit") else None
    finally:
        con.close()

    rc = _run(["test"], project_dir)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert rc == 1, output

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path), output
    with open(rr_path, encoding="utf-8") as fh:
        run_results = json.load(fh)
    assert field(run_results, "status") == "fail"

    results = field(run_results, "results")
    failing = [r for r in results if field(r, "status") == "fail"]
    assert len(failing) == 1, failing
    fk = failing[0]
    assert field(fk, "kind") == "foreign_key"
    assert field(fk, "unique_id") == "entity.shop.orders"
    assert field(fk, "mode") == "test"
    assert field(fk, "failures") == 1

    constraint = field(fk, "constraint")
    assert constraint
    assert constraint in output
    assert field(fk, "name") in output or constraint in output
    assert "1" in output