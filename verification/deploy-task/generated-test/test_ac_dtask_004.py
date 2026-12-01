# hotdocs-criterion: sha256:2cd11a8ce0bb1968a5f856443e3a6845fbed801cb262ad6643ab4c2e7efd1c0f
"""AC-DTASK-004: apply then plan on a two-table project.

Covers: R-DTASK-005

Given a project with two entities on a DuckDB target,
when main(["apply", "--project-dir", dir]) runs and then
main(["plan", "--project-dir", dir]),
then apply returns 0, prints "Apply complete", writes run_results.json with
command apply and status success, both tables exist in the database, and the
second plan prints "No changes."
"""

import json
from pathlib import Path

import pytest

import deploy_task


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_name\n"
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: ref('customer')\n"
)


def _write_project(project_dir: Path, db_path: Path) -> None:
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n" "profile: shop\n",
        encoding="utf-8",
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(str(db_path)) + "\n"
        "      schema: main\n"
        "      threads: 1\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    (models / "shop.yml").write_text(MODEL_YAML, encoding="utf-8")


def _table_names(db_path: Path) -> set:
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT table_name FROM information_schema.tables"
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]).lower() for r in rows}


def test_apply_then_plan_reports_no_changes(tmp_path, capsys, monkeypatch):
    pytest.importorskip("duckdb")

    project_dir = tmp_path / "project"
    db_path = tmp_path / "dev.duckdb"
    _write_project(project_dir, db_path)

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    d = str(project_dir)

    # --- apply ---
    capsys.readouterr()
    rc_apply = deploy_task.main(
        ["apply", "--project-dir", d, "--profiles-dir", d]
    )
    apply_out = capsys.readouterr()
    assert rc_apply == 0, (
        "apply returned " + repr(rc_apply)
        + "\nstdout:\n" + apply_out.out
        + "\nstderr:\n" + apply_out.err
    )
    assert "Apply complete" in apply_out.out, apply_out.out

    run_results_path = project_dir / "target" / "run_results.json"
    assert run_results_path.is_file(), "run_results.json was not written"
    run_results = json.loads(run_results_path.read_text(encoding="utf-8"))
    assert run_results["command"] == "apply"
    assert run_results["status"] == "success"

    tables = _table_names(db_path)
    assert "customer" in tables, tables
    assert "orders" in tables, tables

    # --- plan after apply ---
    rc_plan = deploy_task.main(
        ["plan", "--project-dir", d, "--profiles-dir", d]
    )
    plan_out = capsys.readouterr()
    assert rc_plan == 0, (
        "plan returned " + repr(rc_plan)
        + "\nstdout:\n" + plan_out.out
        + "\nstderr:\n" + plan_out.err
    )
    assert "No changes." in plan_out.out, plan_out.out