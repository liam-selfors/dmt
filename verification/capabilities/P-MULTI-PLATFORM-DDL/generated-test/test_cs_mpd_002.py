# hotdocs-criterion: sha256:521b01dfa895947d6a289d2cc413a3b5a46a5a4a430e55c70a256144949c0047
"""CS-MPD-002: on a synapse target, the orders-to-customer foreign key is
not rendered as DDL and the plan lists it with enforcement mode "test"."""

import json
import os
from pathlib import Path

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(d):
    d = Path(d)
    (d / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    dev_path = str(d / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: synapse\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(dev_path) + "\n"
        "      schema: main\n"
        "    synapse:\n"
        "      type: synapse\n"
        "      schema: main\n"
    )
    (d / "profiles.yml").write_text(profiles)
    models = d / "models"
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
        "        type: \"decimal(12,2)\"\n"
    )
    return d


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path, capsys):
    project = _write_project(tmp_path)

    code = deploy_task.main(
        ["plan", "--offline", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    out = capsys.readouterr()
    assert code == 0, out.out + out.err

    plan_path = project / "target" / "plan.json"
    assert plan_path.is_file(), "plan.json was not written"
    plan = json.loads(plan_path.read_text())

    steps = field(plan, "steps")
    assert steps, "the offline plan has no steps"
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), sql

    plan_sql = project / "target" / "plan.sql"
    if plan_sql.is_file():
        assert "FOREIGN KEY" not in plan_sql.read_text().upper()

    enforcement = field(plan, "enforcement")
    orders_keys = [k for k in enforcement if k.split(".")[-1] == "orders"]
    assert len(orders_keys) == 1, sorted(enforcement)
    orders_modes = enforcement[orders_keys[0]]

    fk_names = [n for n in orders_modes if "customer" in n.lower()]
    assert len(fk_names) == 1, orders_modes
    assert orders_modes[fk_names[0]] == "test", orders_modes