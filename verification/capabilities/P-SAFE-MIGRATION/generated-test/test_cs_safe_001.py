# hotdocs-criterion: sha256:defe989d2de3c0de0150e7aa407e252a1dfd5edf654fac3b4fa5245f2a16cb7a
"""CS-SAFE-001 (P-SAFE-MIGRATION).

Given a project with entities "customer" and "orders" and a duckdb
  target pointing at an empty database file
When "dmt apply" runs, then "dmt plan" runs again
Then the apply exits 0 and creates both tables, and the second plan
  contains no steps
"""

import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "        nullable: false\n"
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


def _write_project(project_dir):
    db_path = os.path.join(project_dir, "dev.duckdb")
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + json.dumps(db_path) + "\n"
            "      schema: main\n"
        )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as f:
        f.write(MODEL)
    return db_path


def _run(verb, project_dir, capsys, *args):
    argv = [verb] + list(args) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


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


def test_cs_safe_001_apply_then_plan_has_no_steps(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = _write_project(project_dir)

    # An empty database file.
    duckdb.connect(database=db_path).close()
    assert os.path.isfile(db_path)
    assert not ({"customer", "orders"} & _tables(duckdb, db_path))

    code, output = _run("apply", project_dir, capsys)
    assert code == 0, output

    tables = _tables(duckdb, db_path)
    assert "customer" in tables, (tables, output)
    assert "orders" in tables, (tables, output)

    plan_path = os.path.join(project_dir, "target", "plan.json")
    if os.path.exists(plan_path):
        os.remove(plan_path)

    code, output = _run("plan", project_dir, capsys)
    assert code == 0, output
    assert os.path.isfile(plan_path), output
    with open(plan_path) as f:
        plan = json.load(f)
    steps = field(plan, "steps")
    assert steps == [], (steps, output)