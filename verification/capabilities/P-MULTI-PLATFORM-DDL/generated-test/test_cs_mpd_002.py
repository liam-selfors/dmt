# hotdocs-criterion: sha256:e061be7fb352e0b642e792a1356d68809028940f92e5abcdc1db720a0554cf7d
"""CS-MPD-002: on a synapse target, an offline plan renders no FOREIGN KEY
and lists the orders-to-customer foreign key with enforcement mode "test"."""

import json
from pathlib import Path

import conformance_task
import deploy_task
import dialect_bigquery
import dialect_core
import dialect_databricks
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_registry
import dialect_snowflake
import dialect_tsql
import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir.resolve() / "dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
        + "    synapse:\n"
        + "      type: synapse\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    models = project_dir / "models"
    models.mkdir()
    model = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    description: \"Customers\"\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string(320)\n"
        + "        nullable: false\n"
        + "  - name: orders\n"
        + "    description: \"Orders\"\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "        references: \"ref('customer')\"\n"
        + "      - name: amount\n"
        + "        type: \"decimal(12,2)\"\n"
    )
    (models / "shop.yml").write_text(model, encoding="utf-8")


def test_cs_mpd_002_synapse_plan_has_no_foreign_key_and_fk_is_test(tmp_path, capsys):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    write_project(project_dir)

    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--target",
            "synapse",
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
    assert steps, "the plan has no steps"
    statements = [field(step, "sql") or "" for step in steps]
    assert any("CREATE TABLE" in s.upper() for s in statements), statements
    for sql in statements:
        assert "FOREIGN KEY" not in sql.upper(), sql

    enforcement = field(plan, "enforcement")
    orders_id = "entity.shop.orders"
    assert orders_id in enforcement, enforcement
    orders_modes = enforcement[orders_id]

    fk_entries = {
        name: mode
        for name, mode in orders_modes.items()
        if "customer" in name.lower()
    }
    assert fk_entries, (
        "no orders-to-customer foreign key listed in the plan's enforcement: "
        + repr(orders_modes)
    )
    for name, mode in fk_entries.items():
        assert mode == "test", (name, mode, orders_modes)