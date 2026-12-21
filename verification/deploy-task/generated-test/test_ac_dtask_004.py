# hotdocs-criterion: sha256:846ca217198f55cd6548e03913840dcfb5f9ecae7ffa4728ee8bb313f84fd771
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
    project_dir = os.path.join(str(root), "proj")
    os.makedirs(project_dir, exist_ok=True)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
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
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: customer_name\n"
        + "        type: string\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "      - name: amount\n"
        + "        type: decimal(10,2)\n",
    )
    return project_dir, db_path


def test_ac_dtask_004_apply_then_plan_converges(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    project_dir, db_path = _make_project(tmp_path)
    monkeypatch.chdir(project_dir)

    capsys.readouterr()
    rc_apply = deploy_task.main(["apply", "--project-dir", project_dir])
    apply_out = capsys.readouterr()
    assert rc_apply == 0, apply_out.out + apply_out.err
    assert "Apply complete" in apply_out.out

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path, encoding="utf-8") as fh:
        rr = json.load(fh)
    assert rr["command"] == "apply"
    assert rr["status"] == "success"

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT lower(table_name) FROM information_schema.tables "
            "WHERE lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    names = {r[0] for r in rows}
    assert "customer" in names
    assert "orders" in names

    rc_plan = deploy_task.main(["plan", "--project-dir", project_dir])
    plan_out = capsys.readouterr()
    assert rc_plan == 0, plan_out.out + plan_out.err
    assert "No changes." in plan_out.out