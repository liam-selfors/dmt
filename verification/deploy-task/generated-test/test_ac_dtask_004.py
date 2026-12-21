# hotdocs-criterion: sha256:f431e5ea2f8a1729d57886665171b5c3291ac265477a1c10e58341d4370b3dfa
"""AC-DTASK-004: apply a fresh project, then plan again and see no changes.

Covers R-DTASK-005.
"""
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


def _make_project(root):
    project_dir = os.path.join(str(root), "shop")
    os.makedirs(project_dir, exist_ok=True)
    db_path = os.path.join(str(root), "dev.duckdb")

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
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_name\n"
        + "        type: string\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: amount\n"
        + "        type: bigint\n",
    )
    return project_dir, db_path


def test_apply_then_plan_reports_no_changes(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project_dir, db_path = _make_project(tmp_path)

    rc_apply = deploy_task.main(["apply", "--project-dir", project_dir])
    apply_out = capsys.readouterr()
    assert rc_apply == 0, (apply_out.out, apply_out.err)
    assert "Apply complete" in apply_out.out, (apply_out.out, apply_out.err)

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path, encoding="utf-8") as fh:
        run_results = json.load(fh)
    assert field(run_results, "command") == "apply"
    assert field(run_results, "status") == "success"

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT lower(table_name) FROM information_schema.tables "
            "WHERE lower(table_name) IN ('customer', 'orders')"
        ).fetchall()
    finally:
        con.close()
    names = {r[0] for r in rows}
    assert names == {"customer", "orders"}, names

    deploy_task.main(["plan", "--project-dir", project_dir])
    plan_out = capsys.readouterr()
    assert "No changes." in plan_out.out, (plan_out.out, plan_out.err)