# hotdocs-criterion: sha256:998dfca11a7b337e44c8517d273960cbdedb707f1d8c803977172e4b450e9e99
import json
import os
from pathlib import Path

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(root):
    project = root / "proj"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n"
    )
    db_path = str(root / "warehouse.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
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
        "      - name: full_name\n"
        "        type: string\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: amount\n"
        "        type: bigint\n"
    )
    return project, db_path


def test_ac_dtask_004_apply_then_plan_converges(tmp_path, capsys, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    project, db_path = _write_project(tmp_path)
    project_dir = str(project)

    rc = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    out = capsys.readouterr()
    assert rc == 0, "apply returned " + repr(rc) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    assert "Apply complete" in out.out

    run_results_path = project / "target" / "run_results.json"
    assert run_results_path.is_file()
    run_results = json.loads(run_results_path.read_text())
    assert run_results["command"] == "apply"
    assert run_results["status"] == "success"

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

    rc2 = deploy_task.main(
        ["plan", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    out2 = capsys.readouterr()
    assert rc2 == 0, "plan returned " + repr(rc2) + "\nstdout:\n" + out2.out + "\nstderr:\n" + out2.err
    assert "No changes." in out2.out