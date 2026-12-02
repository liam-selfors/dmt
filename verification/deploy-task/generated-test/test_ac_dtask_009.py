# hotdocs-criterion: sha256:417ea9f783d2a5331b3248df16c78aed1eade840cd4f69220f92d3c75c3acc52
"""AC-DTASK-009: `plan --select audit_log` plans only the selected entity's steps."""
import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _models(with_note):
    note = ""
    if with_note:
        note = (
            "      - name: note\n"
            "        type: string\n"
            "        nullable: true\n"
        )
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
        "        references: \"ref('customer')\"\n"
        + note
        + "  - name: audit_log\n"
        "    columns:\n"
        "      - name: audit_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        + note
    )


def _setup_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    _write(str(project / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    db_path = str(tmp_path / "shop.duckdb")
    _write(
        str(project / "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    _write(str(project / "models" / "shop.yml"), _models(False))
    return project


def _step_mentions_note(step):
    reasons = field(step, "reasons") or []
    for reason in reasons:
        column = field(reason, "column")
        if isinstance(column, str) and column.lower() == "note":
            return True
    sql = (field(step, "sql") or "").upper()
    return "ADD" in sql and "NOTE" in sql


def test_plan_with_select_only_plans_selected_entity(tmp_path, monkeypatch):
    project = _setup_project(tmp_path)
    monkeypatch.chdir(str(tmp_path))
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project))
    monkeypatch.delenv("DMT_TARGET", raising=False)
    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    rc = deploy_task.main(["apply"] + common)
    assert rc == 0, "initial apply failed with exit code " + repr(rc)

    _write(str(project / "models" / "shop.yml"), _models(True))

    rc = deploy_task.main(["plan"] + common + ["-s", "audit_log"])
    assert rc == 0

    plan_path = project / "target" / "plan.json"
    assert plan_path.is_file()
    with open(str(plan_path), encoding="utf-8") as fh:
        plan = json.load(fh)

    steps = plan["steps"]
    assert len(steps) >= 1

    non_schema = [s for s in steps if field(s, "phase") != "create_schema"]
    for step in non_schema:
        assert field(step, "unique_id") == "entity.shop.audit_log", (
            "unexpected step for " + repr(field(step, "unique_id"))
        )
    assert any(_step_mentions_note(s) for s in non_schema), (
        "no step adds column note: " + repr(non_schema)
    )