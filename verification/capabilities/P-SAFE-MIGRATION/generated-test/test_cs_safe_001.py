# hotdocs-criterion: sha256:a10aa15a0ddd8af6c5312b110ba12c4aaa72dddefac5004e617dd7858f3b2a78
import json
import os

import pytest

import deploy_task

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(project_dir):
    db_path = os.path.join(str(project_dir), "dev.duckdb")

    # An empty database file: a freshly created DuckDB database with no tables.
    con = duckdb.connect(db_path)
    con.close()

    with open(os.path.join(str(project_dir), "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")

    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    with open(os.path.join(str(project_dir), "profiles.yml"), "w") as fh:
        fh.write(profiles)

    models_dir = os.path.join(str(project_dir), "models")
    os.makedirs(models_dir, exist_ok=True)
    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string(320)\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: \"ref('customer')\"\n"
        "      - name: amount\n"
        "        type: \"decimal(12,2)\"\n"
    )
    with open(os.path.join(models_dir, "shop.yml"), "w") as fh:
        fh.write(model)
    return db_path


def _run(verb, project_dir, *args):
    d = str(project_dir)
    argv = [verb] + list(args) + ["--project-dir", d, "--profiles-dir", d]
    return deploy_task.main(argv)


def test_cs_safe_001_apply_creates_tables_and_replan_is_empty(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    db_path = _write_project(tmp_path)

    apply_code = _run("apply", tmp_path)
    apply_out = capsys.readouterr()
    assert apply_code == 0, (
        "apply exited " + repr(apply_code) + "\nstdout:\n" + apply_out.out
        + "\nstderr:\n" + apply_out.err
    )

    con = duckdb.connect(db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT lower(table_name) FROM information_schema.tables "
            "WHERE lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    tables = {r[0] for r in rows}
    assert "customer" in tables, "customer table not created; tables: " + repr(sorted(tables))
    assert "orders" in tables, "orders table not created; tables: " + repr(sorted(tables))

    plan_json_path = os.path.join(str(tmp_path), "target", "plan.json")
    if os.path.exists(plan_json_path):
        os.remove(plan_json_path)

    plan_code = _run("plan", tmp_path, "--detailed-exitcode")
    plan_out = capsys.readouterr()
    assert plan_code == 0, (
        "second plan exited " + repr(plan_code) + " (expected 0: no changes)\nstdout:\n"
        + plan_out.out + "\nstderr:\n" + plan_out.err
    )

    assert os.path.exists(plan_json_path), "second plan did not write target/plan.json"
    with open(plan_json_path) as fh:
        plan = json.load(fh)
    steps = field(plan, "steps")
    assert list(steps) == [], "second plan has steps: " + repr(steps)