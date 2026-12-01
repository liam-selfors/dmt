# hotdocs-criterion: sha256:405f3da239a9db5180d06a5805891dedb64dafb226760b08d223a8ff0276da79
import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _models_yaml(with_note):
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
        "        references: " + "ref('customer')" + "\n"
        + note
        + "  - name: audit_log\n"
        "    columns:\n"
        "      - name: audit_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        + note
    )


def _write_project(project_dir):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(db_path) + "\n"
            "      schema: main\n"
        )
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as f:
        f.write(_models_yaml(False))


def test_ac_dtask_009_plan_select_limits_steps_to_selected_entity(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    _write_project(project_dir)
    monkeypatch.chdir(project_dir)

    rc = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    assert rc == 0

    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as f:
        f.write(_models_yaml(True))

    rc = deploy_task.main(
        [
            "plan",
            "--project-dir",
            project_dir,
            "--profiles-dir",
            project_dir,
            "-s",
            "audit_log",
        ]
    )
    assert rc == 0

    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path)
    with open(plan_path) as f:
        plan = json.load(f)

    steps = field(plan, "steps")
    assert len(steps) >= 1

    non_schema = [s for s in steps if field(s, "phase") != "create_schema"]
    assert non_schema, "expected steps beyond create_schema"
    for s in non_schema:
        assert field(s, "unique_id") == "entity.shop.audit_log", s

    adds_note = [
        s
        for s in non_schema
        if "ADD COLUMN" in (field(s, "sql") or "").upper()
        and "NOTE" in (field(s, "sql") or "").upper()
    ]
    assert adds_note, non_schema