# hotdocs-criterion: sha256:93bb418245cbf3e81f5c82479851bb0827dd8e0a29fe608cd56ce4c94e38f4bb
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


def _adds_note(step):
    reasons = step.get("reasons") or []
    for r in reasons:
        if isinstance(r, dict) and (r.get("column") or "").lower() == "note":
            return True
    sql = (step.get("sql") or "").upper()
    return "ADD" in sql and "NOTE" in sql


def test_ac_dtask_009_select_limits_plan_to_selected_entity(tmp_path, monkeypatch):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    project = tmp_path / "shop"
    project.mkdir()
    d = str(project)
    db_path = str(tmp_path / "dev.duckdb")

    _write(os.path.join(d, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    _write(
        os.path.join(d, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    model_path = os.path.join(d, "models", "shop.yml")
    _write(model_path, _models(False))

    rc = deploy_task.main(["apply", "--project-dir", d, "--profiles-dir", d])
    assert rc == 0

    _write(model_path, _models(True))

    rc = deploy_task.main(
        ["plan", "--project-dir", d, "--profiles-dir", d, "-s", "audit_log"]
    )
    assert rc == 0

    plan_path = os.path.join(d, "target", "plan.json")
    assert os.path.isfile(plan_path)
    with open(plan_path, encoding="utf-8") as fh:
        plan = json.load(fh)

    steps = plan["steps"]
    assert len(steps) >= 1

    relevant = [s for s in steps if s.get("phase") != "create_schema"]
    for s in relevant:
        assert s.get("unique_id") == "entity.shop.audit_log", s
    assert any(_adds_note(s) for s in relevant), relevant