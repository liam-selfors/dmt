# hotdocs-criterion: sha256:db417980a18fa17be219035a708cf87de8d6428a3026792dd8c22d63ad600e9d
"""CS-SAFE-001: apply to an empty duckdb database creates both tables, and a
second plan contains no steps."""

import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(project_dir):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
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
        "      path: " + json.dumps(db_path) + "\n"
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
        "        type: \"decimal(12,2)\"\n",
    )
    return db_path


def _run(verb, project_dir, capsys, *args):
    capsys.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _main_tables(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(db_path)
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
    db_path = _make_project(project_dir)

    # An empty database file.
    con = duckdb.connect(db_path)
    con.close()
    assert os.path.isfile(db_path)
    assert not ({"customer", "orders"} & _main_tables(db_path))

    apply_code, apply_out = _run("apply", project_dir, capsys)
    assert apply_code == 0, apply_out

    tables = _main_tables(db_path)
    assert "customer" in tables, (tables, apply_out)
    assert "orders" in tables, (tables, apply_out)

    plan_path = os.path.join(project_dir, "target", "plan.json")
    if os.path.exists(plan_path):
        os.remove(plan_path)

    plan_code, plan_out = _run("plan", project_dir, capsys)
    assert plan_code == 0, plan_out

    assert os.path.isfile(plan_path), plan_out
    with open(plan_path, encoding="utf-8") as fh:
        plan = json.load(fh)
    steps = field(plan, "steps")
    assert list(steps) == [], (steps, plan_out)