# hotdocs-criterion: sha256:2a55dadee8a4ba6cf35ef43621d2bd72f4fc30cfdb0d41264c17f9437fcb07a0
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(256)\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "      - name: amount\n"
    "        type: decimal(12,2)\n"
)


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL)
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
    (project / "profiles.yml").write_text(profiles)
    return project, db_path


def test_ac_dtask_004_apply_then_plan_no_changes(tmp_path, capsys, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project, db_path = _make_project(tmp_path)
    d = str(project)

    rc = deploy_task.main(["apply", "--project-dir", d, "--profiles-dir", d])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert "Apply complete" in out.out

    rr_path = os.path.join(d, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path) as fh:
        rr = json.load(fh)
    assert rr["command"] == "apply"
    assert rr["status"] == "success"

    rc2 = deploy_task.main(["plan", "--project-dir", d, "--profiles-dir", d])
    out2 = capsys.readouterr()
    assert rc2 == 0, out2.out + out2.err
    assert "No changes." in out2.out

    con = duckdb.connect(db_path)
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