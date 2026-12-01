# hotdocs-criterion: sha256:c9c05038312f5977fbc9b8818d6249f5cdd24a9c90965badb1bb7e7d7d5d88f1
"""CS-SAFE-001: apply creates both tables on an empty duckdb file, and a
second plan afterwards contains no steps."""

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
        + "      path: " + repr(db_path) + "\n"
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
        + "        nullable: false\n"
        + "        references: \"ref('customer')\"\n"
        + "      - name: amount\n"
        + "        type: \"decimal(12,2)\"\n",
    )
    return db_path


def _common(project_dir):
    return ["--project-dir", project_dir, "--profiles-dir", project_dir]


def _tables_in(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(db_path)
    try:
        rows = con.execute(
            "SELECT lower(table_name) FROM information_schema.tables "
            "WHERE lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    return {r[0] for r in rows}


def test_cs_safe_001_apply_then_plan_is_empty(tmp_path):
    pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = _make_project(project_dir)
    assert not os.path.exists(db_path)

    rc_apply = deploy_task.main(["apply"] + _common(project_dir))
    assert rc_apply == 0, "dmt apply exited " + repr(rc_apply)

    tables = _tables_in(db_path)
    assert "customer" in tables, "customer table missing: " + repr(sorted(tables))
    assert "orders" in tables, "orders table missing: " + repr(sorted(tables))

    plan_path = os.path.join(project_dir, "target", "plan.json")
    if os.path.exists(plan_path):
        os.remove(plan_path)

    rc_plan = deploy_task.main(["plan"] + _common(project_dir))
    assert rc_plan == 0, "second dmt plan exited " + repr(rc_plan)

    assert os.path.isfile(plan_path), "second plan wrote no target/plan.json"
    with open(plan_path, encoding="utf-8") as fh:
        plan = json.load(fh)

    steps = field(plan, "steps")
    assert list(steps) == [], "second plan has steps: " + repr(
        [field(s, "description") if isinstance(s, dict) else s for s in steps]
    )