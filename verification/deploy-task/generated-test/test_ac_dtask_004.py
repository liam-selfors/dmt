# hotdocs-criterion: sha256:f2e5b79513014f933916a586b368c959c3d01b133a23dd1251c6a1dae90c7cd4
"""AC-DTASK-004: apply builds and applies the plan, then a second plan has no changes."""

import json
from pathlib import Path

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_project(root):
    project = root / "proj"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n" "profile: shop\n"
    )
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "models" / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_name\n"
        "        type: string(100)\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: amount\n"
        "        type: decimal(12,2)\n"
    )
    return project, db_path


def test_apply_then_plan_has_no_changes(tmp_path, capsys, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project, db_path = write_project(tmp_path)
    d = str(project)

    capsys.readouterr()
    rc = deploy_task.main(["apply", "--project-dir", d, "--profiles-dir", d])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert "Apply complete" in out.out

    rr_path = project / "target" / "run_results.json"
    assert rr_path.is_file()
    rr = json.loads(rr_path.read_text())
    assert field(rr, "command") == "apply"
    assert field(rr, "status") == "success"

    con = duckdb.connect(db_path, read_only=True)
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

    rc2 = deploy_task.main(["plan", "--project-dir", d, "--profiles-dir", d])
    out2 = capsys.readouterr()
    assert rc2 == 0, out2.out + out2.err
    assert "No changes." in out2.out