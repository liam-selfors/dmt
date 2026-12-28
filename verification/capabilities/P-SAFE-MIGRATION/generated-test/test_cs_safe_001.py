# hotdocs-criterion: sha256:c05d56fbf02e4def29e891de5d67a43c99a4c2276c3bacf6eda04a20d7c0cbfc
"""CS-SAFE-001: apply creates both tables on an empty duckdb file, and a
second plan has no steps."""

import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YML = (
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
)


def _write_project(project_dir):
    db_path = os.path.join(str(project_dir), "dev.duckdb")
    with open(os.path.join(str(project_dir), "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(str(project_dir), "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + json.dumps(db_path) + "\n"
            "      schema: main\n"
        )
    models = os.path.join(str(project_dir), "models")
    os.makedirs(models, exist_ok=True)
    with open(os.path.join(models, "shop.yml"), "w") as fh:
        fh.write(MODEL_YML)
    return db_path


def _run(verb, project_dir, *args):
    d = str(project_dir)
    argv = [verb] + list(args) + ["--project-dir", d, "--profiles-dir", d]
    return deploy_task.main(argv)


def _tables(db_path, duckdb):
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT lower(table_name) FROM information_schema.tables "
            "WHERE lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    return {r[0] for r in rows}


def test_cs_safe_001_apply_then_plan_has_no_steps(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    db_path = _write_project(project_dir)

    # An empty database file.
    con = duckdb.connect(database=db_path)
    con.close()
    assert os.path.isfile(db_path)
    assert "customer" not in _tables(db_path, duckdb)
    assert "orders" not in _tables(db_path, duckdb)

    rc_apply = _run("apply", project_dir)
    out = capsys.readouterr()
    assert rc_apply == 0, "apply failed:\n" + out.out + "\n" + out.err

    tables = _tables(db_path, duckdb)
    assert "customer" in tables, tables
    assert "orders" in tables, tables

    plan_json = os.path.join(str(project_dir), "target", "plan.json")
    if os.path.exists(plan_json):
        os.remove(plan_json)

    rc_plan = _run("plan", project_dir)
    out = capsys.readouterr()
    assert rc_plan == 0, "plan failed:\n" + out.out + "\n" + out.err

    assert os.path.isfile(plan_json), "plan did not write target/plan.json"
    with open(plan_json) as fh:
        plan = json.load(fh)
    steps = field(plan, "steps")
    assert steps == [], "second plan has steps: " + json.dumps(steps, indent=2)

    # The detailed exit code agrees: no changes.
    rc_detail = _run("plan", project_dir, "--detailed-exitcode")
    out = capsys.readouterr()
    assert rc_detail == 0, "plan --detailed-exitcode:\n" + out.out + "\n" + out.err