# hotdocs-criterion: sha256:d43b1cabcc5f7b5d9297e03124b0f8d2015fcf421421694c4d627d128c869ee8
"""CS-SAFE-001: apply to an empty duckdb database, then plan again.

Given a project with entities "customer" and "orders" and a duckdb
target pointing at an empty database file
When "dmt apply" runs, then "dmt plan" runs again
Then the apply exits 0 and creates both tables, and the second plan
contains no steps
"""

import json
import os
from pathlib import Path

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)

    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )

    db_path = str((project_dir / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")

    model = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    description: \"Customers of the shop\"\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string(320)\n"
        + "        nullable: false\n"
        + "      - name: created_at\n"
        + "        type: timestamp_tz\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: \"ref('customer')\"\n"
        + "      - name: amount\n"
        + "        type: \"decimal(12,2)\"\n"
    )
    (project_dir / "models" / "shop.yml").write_text(model, encoding="utf-8")
    return db_path


def _run(verb_args, project_dir, capsys):
    argv = list(verb_args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _tables(db_path):
    duckdb = pytest.importorskip("duckdb")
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

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    db_path = _write_project(project_dir)

    # An empty database file: created, holding no tables.
    con = duckdb.connect(database=db_path)
    con.close()
    assert os.path.exists(db_path)
    assert "customer" not in _tables(db_path)
    assert "orders" not in _tables(db_path)

    apply_code, apply_out = _run(["apply"], project_dir, capsys)
    assert apply_code == 0, "dmt apply failed:\n" + apply_out

    tables = _tables(db_path)
    assert "customer" in tables, "customer table missing; tables: " + repr(sorted(tables))
    assert "orders" in tables, "orders table missing; tables: " + repr(sorted(tables))

    plan_json = project_dir / "target" / "plan.json"
    if plan_json.exists():
        plan_json.unlink()

    plan_code, plan_out = _run(["plan"], project_dir, capsys)
    assert plan_code == 0, "dmt plan failed:\n" + plan_out

    assert plan_json.is_file(), "dmt plan did not write target/plan.json:\n" + plan_out
    plan = json.loads(plan_json.read_text(encoding="utf-8"))
    steps = field(plan, "steps")
    assert steps == [], "second plan has steps: " + repr(steps) + "\n" + plan_out
    assert field(plan, "has_destructive") is False

    # The same conclusion through the documented detailed exit code.
    detailed_code, detailed_out = _run(
        ["plan", "--detailed-exitcode"], project_dir, capsys
    )
    assert detailed_code == 0, "plan --detailed-exitcode reported changes:\n" + detailed_out