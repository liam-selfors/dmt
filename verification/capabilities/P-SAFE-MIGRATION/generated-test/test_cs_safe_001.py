# hotdocs-criterion: sha256:338ba348b6ea3817574df20cec70b9ea90558964af41e03e7f9e017dc2930f67
"""CS-SAFE-001: apply to an empty duckdb file creates both tables, and a
second plan contains no steps."""

import json
import os

import duckdb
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
        "      path: " + repr(db_path) + "\n"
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


def _run(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


def test_cs_safe_001_apply_then_plan_is_empty(tmp_path, capsys):
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = _make_project(project_dir)

    # An empty database file.
    con = duckdb.connect(database=db_path)
    con.close()

    apply_code = _run("apply", project_dir)
    apply_out = capsys.readouterr()
    assert apply_code == 0, (
        "apply exited " + repr(apply_code) + "\nstdout:\n" + apply_out.out
        + "\nstderr:\n" + apply_out.err
    )

    plan_code = _run("plan", project_dir)
    plan_out = capsys.readouterr()
    assert plan_code == 0, (
        "plan exited " + repr(plan_code) + "\nstdout:\n" + plan_out.out
        + "\nstderr:\n" + plan_out.err
    )

    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path), "plan did not write target/plan.json"
    with open(plan_path, encoding="utf-8") as fh:
        plan_doc = json.load(fh)
    steps = field(plan_doc, "steps")
    assert steps == [], "second plan has steps: " + repr(steps)

    detailed_code = _run("plan", project_dir, "--detailed-exitcode")
    detailed_out = capsys.readouterr()
    assert detailed_code == 0, (
        "plan --detailed-exitcode exited " + repr(detailed_code)
        + "\nstdout:\n" + detailed_out.out + "\nstderr:\n" + detailed_out.err
    )

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT lower(table_name) FROM information_schema.tables "
            "WHERE lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    tables = {r[0] for r in rows}
    assert "customer" in tables, "customer table missing: " + repr(sorted(tables))
    assert "orders" in tables, "orders table missing: " + repr(sorted(tables))