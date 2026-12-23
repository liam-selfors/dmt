# hotdocs-criterion: sha256:ce675e5cc840a116f849479ed3f24264a43a13b53ebeb7e5b0887f3704fd012c
import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _model_yaml(with_note):
    note = ""
    if with_note:
        note = "      - name: note\n        type: string\n        nullable: true\n"
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        + note
        + "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: " + repr("ref('customer')") + "\n"
        + note
        + "  - name: audit_log\n"
        "    columns:\n"
        "      - name: audit_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        + note
    )


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(_model_yaml(False))


def _adds_note(step):
    sql = field(step, "sql") or ""
    reasons = field(step, "reasons") or []
    for r in reasons:
        if field(r, "column") == "note" and "add" in str(field(r, "kind")).lower():
            return True
    low = sql.lower()
    return "add" in low and "column" in low and "note" in low


def test_ac_dtask_009_select_limits_plan_to_selected_entity(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write_project(project_dir)
    monkeypatch.chdir(project_dir)

    d = str(project_dir)
    rc = deploy_task.main(["apply", "--project-dir", d, "--profiles-dir", d])
    assert rc == 0

    (project_dir / "models" / "shop.yml").write_text(_model_yaml(True))
    plan_path = project_dir / "target" / "plan.json"
    if plan_path.exists():
        os.remove(plan_path)

    rc = deploy_task.main(
        ["plan", "--project-dir", d, "--profiles-dir", d, "-s", "audit_log"]
    )
    assert rc == 0

    assert plan_path.is_file()
    plan = json.loads(plan_path.read_text())
    steps = plan["steps"]
    assert len(steps) >= 1

    non_schema = [s for s in steps if field(s, "phase") != "create_schema"]
    for s in non_schema:
        assert field(s, "unique_id") == "entity.shop.audit_log", s
    assert any(_adds_note(s) for s in non_schema), steps