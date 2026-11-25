# hotdocs-criterion: sha256:cecd2d2dc8d285243ab1e078505a1bdc570d4bd65070199df5b97cae8045939b
import json
from pathlib import Path

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(d):
    d = Path(d)
    (d / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    duckdb_path = str(d / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(duckdb_path) + "\n"
        "      schema: main\n"
        "    synapse:\n"
        "      type: synapse\n"
        "      schema: main\n"
    )
    (d / "profiles.yml").write_text(profiles)
    models = d / "models"
    models.mkdir()
    model = (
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
    (models / "shop.yml").write_text(model)


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path, monkeypatch, capsys):
    project = tmp_path / "project"
    project.mkdir()
    _write_project(project)
    monkeypatch.chdir(project)

    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--target",
            "synapse",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    out = capsys.readouterr()
    assert code == 0, out.out + out.err

    plan_path = project / "target" / "plan.json"
    assert plan_path.is_file()
    plan = json.loads(plan_path.read_text())

    assert field(plan, "adapter_type") == "synapse"

    steps = field(plan, "steps")
    assert steps, "plan has no steps"
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), sql

    plan_sql = project / "target" / "plan.sql"
    if plan_sql.is_file():
        assert "FOREIGN KEY" not in plan_sql.read_text().upper()

    enforcement = field(plan, "enforcement")
    assert "entity.shop.orders" in enforcement, enforcement
    orders_modes = enforcement["entity.shop.orders"]
    fk_names = [
        name
        for name in orders_modes
        if "customer" in name.lower() or name.lower().startswith("fk")
    ]
    assert fk_names, orders_modes
    assert any(orders_modes[name] == "test" for name in fk_names), orders_modes