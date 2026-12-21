# hotdocs-criterion: sha256:bbeca9cab3e636bb2dd89c0e45044f06d43e0e05cd761b38afa497ba60dd068d
"""CS-SAFE-001: apply on an empty duckdb database creates both tables and a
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
    db_path = os.path.join(str(project_dir), "dev.duckdb")

    _write(
        os.path.join(str(project_dir), "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )

    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    _write(os.path.join(str(project_dir), "profiles.yml"), profiles)

    models_dir = os.path.join(str(project_dir), "models")
    os.makedirs(models_dir, exist_ok=True)
    model = (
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
        + "        references: " + repr("ref('customer')").replace("\\", "") + "\n"
        + "      - name: amount\n"
        + "        type: " + repr("decimal(12,2)") + "\n"
    )
    _write(os.path.join(models_dir, "shop.yml"), model)
    return db_path


def _run(verb_args, project_dir):
    d = str(project_dir)
    return deploy_task.main(list(verb_args) + ["--project-dir", d, "--profiles-dir", d])


def test_cs_safe_001_apply_creates_tables_and_replan_is_empty(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = _make_project(project_dir)

    # An empty database file.
    con = duckdb.connect(database=db_path)
    con.close()
    assert os.path.isfile(db_path)

    apply_code = _run(["apply"], project_dir)
    apply_out = capsys.readouterr()
    assert apply_code == 0, (
        "apply exited " + repr(apply_code) + "\nstdout:\n" + apply_out.out
        + "\nstderr:\n" + apply_out.err
    )

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables"
        ).fetchall()
    finally:
        con.close()
    main_tables = {str(r[1]).lower() for r in rows if str(r[0]).lower() == "main"}
    assert "customer" in main_tables, rows
    assert "orders" in main_tables, rows

    plan_path = os.path.join(str(project_dir), "target", "plan.json")
    if os.path.exists(plan_path):
        os.remove(plan_path)

    plan_code = _run(["plan"], project_dir)
    plan_out = capsys.readouterr()
    assert plan_code == 0, (
        "plan exited " + repr(plan_code) + "\nstdout:\n" + plan_out.out
        + "\nstderr:\n" + plan_out.err
    )

    assert os.path.isfile(plan_path), "second plan did not write target/plan.json"
    with open(plan_path, encoding="utf-8") as fh:
        plan = json.load(fh)
    steps = field(plan, "steps")
    assert steps == [], "second plan has steps: " + repr(steps)

    # Cross-check: the detailed exit code reports no changes either.
    detailed_code = _run(["plan", "--detailed-exitcode"], project_dir)
    detailed_out = capsys.readouterr()
    assert detailed_code == 0, (
        "plan --detailed-exitcode exited " + repr(detailed_code) + "\nstdout:\n"
        + detailed_out.out + "\nstderr:\n" + detailed_out.err
    )