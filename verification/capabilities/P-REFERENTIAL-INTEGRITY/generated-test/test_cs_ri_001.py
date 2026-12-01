# hotdocs-criterion: sha256:8248973d5c33f27ef950e6b72b9c92d1ce3d937ca32848b5b777edd37865c487
import json
import os

import pytest

import conformance_task
import connectors
import deploy_task
import dialect_bigquery
import dialect_core
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_snowflake
import dialect_tsql
import dialect_databricks
import integrity_tests
import migration_planner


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
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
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


def _run(verb, project_dir, *extra):
    argv = [verb] + list(extra) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


def test_cs_ri_001_duckdb_fk_test_reports_orphan(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path)
    db_path = _make_project(project_dir)

    rc = _run("apply", project_dir)
    apply_out = capsys.readouterr()
    assert rc == 0, apply_out.out + apply_out.err

    con = duckdb.connect(database=db_path, read_only=False)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (10, 1)")
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (11, 999)")
    finally:
        con.close()

    rc = _run("test", project_dir)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert rc == 1, output

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path), output
    with open(rr_path, encoding="utf-8") as fh:
        run_results = json.load(fh)
    assert run_results["command"] == "test"
    assert run_results["status"] == "fail"

    failing = [r for r in run_results["results"] if r["status"] == "fail"]
    assert len(failing) == 1, run_results["results"]
    result = failing[0]
    assert result["kind"] == "foreign_key"
    assert result["mode"] == "test"
    assert result["unique_id"] == "entity.shop.orders"
    assert result["failures"] == 1
    constraint = result["constraint"]
    assert "customer" in constraint
    assert constraint in result["name"]

    # The output names the failing foreign key and reports one violating row.
    assert constraint in output or result["name"] in output, output
    assert "1" in output, output