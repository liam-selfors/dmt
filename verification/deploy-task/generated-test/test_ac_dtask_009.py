# hotdocs-criterion: sha256:f274366e71eaec1917fdb36fba2bf1f7c0bdfad3f72cfdacba63bd36ccdefb54
import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROJECT_YML = "name: shop\nconfig-version: 1\nprofile: shop\n"


def _profiles(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
        "      threads: 1\n"
    )


def _models(score_type, amount_type, seq_type):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: score\n"
        "        type: " + score_type + "\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: ref('customer')\n"
        "      - name: amount\n"
        "        type: " + amount_type + "\n"
        "  - name: audit_log\n"
        "    columns:\n"
        "      - name: audit_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: seq\n"
        "        type: " + seq_type + "\n"
    )


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_plan_select_concerns_only_selected_entity(tmp_path):
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    db_path = str(tmp_path / "dev.duckdb")
    _write(os.path.join(project_dir, "dmt_project.yml"), PROJECT_YML)
    _write(os.path.join(project_dir, "profiles.yml"), _profiles(db_path))
    model_path = os.path.join(project_dir, "models", "shop.yml")
    _write(model_path, _models("integer", "integer", "integer"))

    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    rc = deploy_task.main(["apply"] + common)
    assert rc == 0

    # change a column of each entity (widen integer -> bigint)
    _write(model_path, _models("bigint", "bigint", "bigint"))

    rc = deploy_task.main(["plan"] + common + ["-s", "audit_log"])
    assert rc == 0

    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path)
    with open(plan_path, encoding="utf-8") as fh:
        plan = json.load(fh)

    steps = field(plan, "steps")
    relevant = [s for s in steps if field(s, "phase") != "create_schema"]
    assert relevant, "expected at least one step for audit_log"
    for step in relevant:
        assert field(step, "unique_id") == "entity.shop.audit_log", step
        rk = field(step, "relation_key")
        assert rk is None or str(rk).lower().endswith("audit_log"), step
    for step in steps:
        uid = field(step, "unique_id")
        assert uid not in ("entity.shop.customer", "entity.shop.orders"), step