# hotdocs-criterion: sha256:6ea3a3f8938e00cf95b0a2b54af8f9f1412cf7a6e6ed9cdb86ee539ca155e644
import json
import os
from pathlib import Path

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(project_dir):
    db_path = str(project_dir / "dev.duckdb")
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(
        project_dir / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    _write(
        project_dir / "models" / "shop.yml",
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


def _args(verb, project_dir, *extra):
    return [verb, *extra, "--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]


def test_cs_ri_001_orphan_order_fails_foreign_key_integrity_test(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    db_path = _make_project(project_dir)

    rc = deploy_task.main(_args("apply", project_dir))
    out = capsys.readouterr()
    assert rc == 0, "apply failed: " + out.out + out.err

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
        # the foreign key resolved to "test" on duckdb, so the orphan row is accepted
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 99)")
    finally:
        con.close()

    rc = deploy_task.main(_args("test", project_dir))
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert rc == 1, "expected exit 1, got " + repr(rc) + "; output:\n" + output

    run_results_path = project_dir / "target" / "run_results.json"
    assert run_results_path.is_file(), "target/run_results.json was not written"
    run_results = json.loads(run_results_path.read_text(encoding="utf-8"))
    assert field(run_results, "status") == "fail"

    results = field(run_results, "results")
    failing = [r for r in results if field(r, "status") != "pass"]
    assert len(failing) == 1, "expected exactly one failing test, got " + repr(failing)

    fk = failing[0]
    assert field(fk, "status") == "fail"
    assert field(fk, "kind") == "foreign_key"
    assert field(fk, "unique_id") == "entity.shop.orders"
    assert field(fk, "mode") == "test"
    assert field(fk, "failures") == 1

    constraint = field(fk, "constraint")
    name = field(fk, "name")
    assert constraint, "the failing test does not name its foreign key"
    assert constraint in name
    assert "orders" in name

    # the command's output names the failing foreign key test
    assert name in output or constraint in output, (
        "output does not name the foreign key " + repr(constraint) + ":\n" + output
    )
    assert "1" in output