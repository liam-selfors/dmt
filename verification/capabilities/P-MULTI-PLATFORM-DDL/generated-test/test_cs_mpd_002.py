# hotdocs-criterion: sha256:efb6769adf7d182c49a6bdc0c6c0abd1460ed87b2d606e21a8b2aa407ab5f777
import json
import os
from pathlib import Path

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n", encoding="utf-8"
    )
    dev_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: synapse\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(dev_path) + "\n"
        "      schema: main\n"
        "    synapse:\n"
        "      type: synapse\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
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
        "        type: \"decimal(12,2)\"\n",
        encoding="utf-8",
    )


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir)
    d = str(project_dir)

    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--target",
            "synapse",
            "--project-dir",
            d,
            "--profiles-dir",
            d,
        ]
    )
    out = capsys.readouterr()
    assert code == 0, "plan failed: " + out.out + out.err

    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), "plan.json was not written"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))

    assert plan.get("adapter_type") == "synapse"

    steps = plan["steps"]
    assert steps, "plan has no steps"
    sqls = [field(s, "sql") or "" for s in steps]
    assert any("CREATE TABLE" in s.upper() for s in sqls), sqls
    for s in sqls:
        assert "FOREIGN KEY" not in s.upper(), "statement contains FOREIGN KEY: " + s

    plan_sql = project_dir / "target" / "plan.sql"
    if plan_sql.is_file():
        assert "FOREIGN KEY" not in plan_sql.read_text(encoding="utf-8").upper()

    enforcement = plan["enforcement"]
    orders_keys = [
        k for k in enforcement if k == "entity.shop.orders" or k.endswith(".orders")
    ]
    assert orders_keys, "orders missing from enforcement: " + repr(enforcement)
    orders_modes = enforcement[orders_keys[0]]

    fk_entries = {
        name: mode
        for name, mode in orders_modes.items()
        if "customer" in name.lower() or name.lower().startswith("fk")
    }
    assert fk_entries, "no orders-to-customer foreign key in enforcement: " + repr(
        orders_modes
    )
    assert any(mode == "test" for mode in fk_entries.values()), (
        "foreign key not in test mode: " + repr(fk_entries)
    )