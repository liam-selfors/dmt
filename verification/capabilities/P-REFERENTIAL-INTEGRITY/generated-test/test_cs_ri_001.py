# hotdocs-criterion: sha256:a064b9454221f880c3798d4283d9c236903a21edea6cb340c4f4fc90fd2da138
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
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles)
    model = (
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
    _write(os.path.join(project_dir, "models", "shop.yml"), model)
    return db_path


def _run(verb, project_dir, capsys, extra=None):
    argv = [verb] + list(extra or []) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    rc = deploy_task.main(argv)
    captured = capsys.readouterr()
    return rc, captured.out + captured.err


def test_cs_ri_001_orphan_order_fails_fk_integrity_test(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = _build_project(project_dir)

    rc, out = _run("apply", project_dir, capsys)
    assert rc == 0, "dmt apply failed (" + repr(rc) + "): " + out

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (2, 99)")
    finally:
        con.close()

    rc, out = _run("test", project_dir, capsys)
    assert rc == 1, "expected exit 1, got " + repr(rc) + ": " + out

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path), "run_results.json not written"
    with open(rr_path, encoding="utf-8") as fh:
        run_results = json.load(fh)
    assert field(run_results, "status") == "fail"

    results = field(run_results, "results")
    failing = [r for r in results if field(r, "status") != "pass"]
    assert len(failing) == 1, "expected exactly one failing test: " + repr(results)
    fk = failing[0]
    assert field(fk, "kind") == "foreign_key"
    assert field(fk, "unique_id") == "entity.shop.orders"
    assert field(fk, "mode") == "test"
    assert field(fk, "status") == "fail"
    assert field(fk, "failures") == 1

    fk_name = field(fk, "constraint")
    assert fk_name
    assert fk_name in out or field(fk, "name") in out, (
        "output does not name the foreign key " + repr(fk_name) + ": " + out
    )
    assert "1" in out