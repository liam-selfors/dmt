# hotdocs-criterion: sha256:af1fa15fa5038b1c117d71b338664291265cae3218c86d2188e00a2212af59e0
"""CS-SAFE-001: apply creates both tables on an empty duckdb file, and a
second plan contains no steps."""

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


def _make_project(project_dir, db_path):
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
        + "      - name: email\n"
        + "        type: string(320)\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: \"ref('customer')\"\n"
        + "      - name: amount\n"
        + "        type: \"decimal(12,2)\"\n",
    )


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


def test_cs_safe_001_apply_then_plan_has_no_steps(tmp_path):
    duckdb = pytest.importorskip("duckdb")

    project_dir = str((tmp_path / "project").resolve())
    os.makedirs(project_dir)
    db_path = os.path.join(project_dir, "dev.duckdb")

    # An empty database file.
    duckdb.connect(database=db_path).close()
    assert os.path.isfile(db_path)
    assert not ({"customer", "orders"} & _tables(duckdb, db_path))

    _make_project(project_dir, db_path)

    apply_code = _run("apply", project_dir)
    assert apply_code == 0

    tables = _tables(duckdb, db_path)
    assert "customer" in tables
    assert "orders" in tables

    plan_json = os.path.join(project_dir, "target", "plan.json")
    if os.path.exists(plan_json):
        os.remove(plan_json)

    plan_code = _run("plan", project_dir)
    assert plan_code == 0

    assert os.path.isfile(plan_json)
    with open(plan_json, encoding="utf-8") as fh:
        plan = json.load(fh)
    steps = field(plan, "steps")
    assert list(steps) == []