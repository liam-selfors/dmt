# hotdocs-criterion: sha256:7a4e2cc94d33e98a98b41f3d173702c1ab747477da7ee5b84c86626639d44bf7
"""CS-MPD-002: on a synapse target, an offline plan renders no FOREIGN KEY
and lists the orders-to-customer foreign key with enforcement mode "test"."""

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


def make_project(root: Path) -> Path:
    project = root / "project"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    duckdb_path = str((project / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(duckdb_path) + "\n"
        "      schema: main\n"
        "    synapse:\n"
        "      type: synapse\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles)
    (project / "models").mkdir()
    (project / "models" / "shop.yml").write_text(MODEL)
    return project


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path, capsys):
    project = make_project(tmp_path)
    argv = [
        "plan",
        "--offline",
        "--target",
        "synapse",
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(project),
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == 0, output

    plan_path = project / "target" / "plan.json"
    assert plan_path.is_file(), output
    plan = json.loads(plan_path.read_text())

    steps = field(plan, "steps")
    assert steps, "plan has no steps"
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), sql

    sql_path = project / "target" / "plan.sql"
    if sql_path.is_file():
        assert "FOREIGN KEY" not in sql_path.read_text().upper()

    enforcement = field(plan, "enforcement")
    orders_keys = [
        k for k in enforcement
        if k == "entity.shop.orders" or k.endswith(".orders")
    ]
    assert orders_keys, enforcement
    orders_modes = enforcement[orders_keys[0]]
    fk_entries = {
        name: mode
        for name, mode in orders_modes.items()
        if "customer" in name.lower() or name.lower().startswith("fk")
    }
    assert fk_entries, orders_modes
    assert any(mode == "test" for mode in fk_entries.values()), orders_modes