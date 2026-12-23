# hotdocs-criterion: sha256:9215c058ff234b3abd864b130ebfd9845331e13fe1eed4f3370b953d29b74bfa
import json
from pathlib import Path

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "        nullable: false\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('customer')\"\n"
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
)


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: synapse\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL, encoding="utf-8")


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir)

    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == 0, output

    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), output
    plan = json.loads(plan_path.read_text(encoding="utf-8"))

    assert field(plan, "adapter_type") == "synapse"

    steps = field(plan, "steps")
    assert steps, "plan has no steps"
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), sql

    plan_sql = project_dir / "target" / "plan.sql"
    if plan_sql.is_file():
        assert "FOREIGN KEY" not in plan_sql.read_text(encoding="utf-8").upper()

    enforcement = field(plan, "enforcement")
    orders_ids = [uid for uid in enforcement if uid.split(".")[-1] == "orders"]
    assert orders_ids, enforcement
    orders_modes = enforcement[orders_ids[0]]

    fk_entries = {
        name: mode
        for name, mode in orders_modes.items()
        if "customer" in name.lower() and not name.lower().startswith("pk")
    }
    assert fk_entries, orders_modes
    assert "test" in fk_entries.values(), orders_modes