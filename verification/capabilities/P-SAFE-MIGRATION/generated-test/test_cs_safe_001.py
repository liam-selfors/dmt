# hotdocs-criterion: sha256:e7488957b48abef8a8d9e41b75716451a4d4b81487dee3fe16e6c23f4807ccba
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YAML = (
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


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(project_dir, db_path):
    _write(os.path.join(project_dir, "dmt_project.yml"),
           "name: shop\nconfig-version: 1\n")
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
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    _write(os.path.join(project_dir, "models", "shop.yml"), MODEL_YAML)


def _run(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


def _tables(duckdb, db_path):
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main'"
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]).lower() for r in rows}


def test_cs_safe_001_apply_then_plan_is_empty(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project_dir = str(tmp_path.resolve())
    db_path = os.path.join(project_dir, "dev.duckdb")

    # An empty database file: a valid DuckDB database with no tables.
    con = duckdb.connect(database=db_path)
    con.close()
    assert os.path.isfile(db_path)

    _make_project(project_dir, db_path)

    rc_apply = _run("apply", project_dir)
    out = capsys.readouterr()
    assert rc_apply == 0, (
        "apply exited " + repr(rc_apply) + "\nstdout:\n" + out.out
        + "\nstderr:\n" + out.err
    )

    tables = _tables(duckdb, db_path)
    assert "customer" in tables, "tables after apply: " + repr(sorted(tables))
    assert "orders" in tables, "tables after apply: " + repr(sorted(tables))

    plan_json = os.path.join(project_dir, "target", "plan.json")
    if os.path.exists(plan_json):
        os.remove(plan_json)

    rc_plan = _run("plan", project_dir)
    out = capsys.readouterr()
    assert rc_plan == 0, (
        "plan exited " + repr(rc_plan) + "\nstdout:\n" + out.out
        + "\nstderr:\n" + out.err
    )

    assert os.path.isfile(plan_json), "plan did not write target/plan.json"
    with open(plan_json, encoding="utf-8") as fh:
        plan = json.load(fh)
    steps = field(plan, "steps")
    assert steps == [], (
        "second plan has steps: "
        + repr([s.get("description") if isinstance(s, dict) else s for s in steps])
    )