# hotdocs-criterion: sha256:d43a5b374393e3fc6c00c594d2495cf4e7f131661f33db82420186af8cd008f0
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YAML = (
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


def build_project(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YAML, encoding="utf-8")
    db_path = str(project / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    return project, db_path


def test_apply_then_plan_reports_no_changes(tmp_path, capsys, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    project, db_path = build_project(tmp_path)
    monkeypatch.chdir(str(project))
    d = str(project)

    capsys.readouterr()
    rc = deploy_task.main(["apply", "--project-dir", d])
    out_apply = capsys.readouterr()
    assert rc == 0, out_apply.out + out_apply.err
    assert "Apply complete" in out_apply.out

    rr_path = os.path.join(d, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path, encoding="utf-8") as fh:
        rr = json.load(fh)
    assert field(rr, "command") == "apply"
    assert field(rr, "status") == "success"

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT lower(table_name) FROM information_schema.tables"
        ).fetchall()
    finally:
        con.close()
    names = {r[0] for r in rows}
    assert "customer" in names
    assert "orders" in names

    rc2 = deploy_task.main(["plan", "--project-dir", d])
    out_plan = capsys.readouterr()
    assert rc2 == 0, out_plan.out + out_plan.err
    assert "No changes." in out_plan.out