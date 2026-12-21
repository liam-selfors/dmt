# hotdocs-criterion: sha256:d69e0183403a3be45f96db984c3454859d05d2f6a8bcdd78f866bf709f05ef91
"""CS-MPD-002: a synapse offline plan declares no FOREIGN KEY and lists the
orders-to-customer foreign key with enforcement mode "test"."""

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
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    duckdb_path = str((project_dir / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        "  target: syn\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(duckdb_path) + "\n"
        "      schema: main\n"
        "    syn:\n"
        "      type: synapse\n"
        "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    (project_dir / "models" / "shop.yml").write_text(MODEL, encoding="utf-8")


def test_cs_mpd_002_synapse_plan_has_no_foreign_key_and_lists_it_as_test(tmp_path):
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
    assert code == 0

    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), "dmt plan did not write target/plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))

    assert field(plan, "adapter_type") == "synapse"

    steps = field(plan, "steps")
    assert steps, "the offline plan against an empty catalog should have steps"
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), (
            "statement contains FOREIGN KEY: " + sql
        )

    plan_sql_path = project_dir / "target" / "plan.sql"
    if plan_sql_path.is_file():
        assert "FOREIGN KEY" not in plan_sql_path.read_text(encoding="utf-8").upper()

    enforcement = field(plan, "enforcement")
    orders_ids = [
        uid for uid in enforcement if uid == "entity.shop.orders" or uid.endswith(".orders")
    ]
    assert orders_ids, "plan enforcement does not list the orders entity: " + repr(
        sorted(enforcement)
    )
    orders_modes = enforcement[orders_ids[0]]

    fk_entries = {
        name: mode
        for name, mode in orders_modes.items()
        if "customer" in name.lower() and not name.lower().startswith("pk")
    }
    assert fk_entries, (
        "orders-to-customer foreign key not listed in plan enforcement: "
        + repr(orders_modes)
    )
    assert any(mode == "test" for mode in fk_entries.values()), (
        "orders-to-customer foreign key is not in mode test: " + repr(fk_entries)
    )