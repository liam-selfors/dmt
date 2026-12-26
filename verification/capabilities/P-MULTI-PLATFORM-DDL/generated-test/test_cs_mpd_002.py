# hotdocs-criterion: sha256:ab73137e33586d80ee856fcc1860605c4d715d57c315e76c809f9924315760ae
"""CS-MPD-002: on a synapse target, an offline plan renders no FOREIGN KEY
and lists the orders-to-customer foreign key with enforcement mode "test"."""

import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def build_project(root):
    root = os.path.abspath(str(root))
    write(os.path.join(root, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    duck_path = os.path.join(root, "dev.duckdb")
    write(
        os.path.join(root, "profiles.yml"),
        "shop:\n"
        "  target: synapse\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(duck_path) + "\n"
        "      schema: main\n"
        "    synapse:\n"
        "      type: synapse\n"
        "      schema: main\n",
    )
    write(
        os.path.join(root, "models", "shop.yml"),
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
    )
    return root


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path, capsys):
    root = build_project(tmp_path / "project")

    code = deploy_task.main(
        ["plan", "--offline", "--project-dir", root, "--profiles-dir", root]
    )
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == 0, "dmt plan --offline exited " + repr(code) + ":\n" + output

    plan_path = os.path.join(root, "target", "plan.json")
    assert os.path.isfile(plan_path), "plan.json not written:\n" + output
    with open(plan_path, encoding="utf-8") as fh:
        plan = json.load(fh)

    assert field(plan, "adapter_type") == "synapse"

    steps = field(plan, "steps")
    assert steps, "plan has no steps"
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), (
            "step renders a FOREIGN KEY on synapse: " + sql
        )

    sql_path = os.path.join(root, "target", "plan.sql")
    if os.path.isfile(sql_path):
        with open(sql_path, encoding="utf-8") as fh:
            assert "FOREIGN KEY" not in fh.read().upper()

    enforcement = field(plan, "enforcement")
    orders_keys = [k for k in enforcement if k.split(".")[-1] == "orders"]
    assert orders_keys, "no orders entity in enforcement: " + repr(enforcement)
    orders_modes = enforcement[orders_keys[0]]

    fk_entries = {
        name: mode
        for name, mode in orders_modes.items()
        if "customer" in name.lower() and not name.lower().startswith("pk")
    }
    assert fk_entries, (
        "orders-to-customer foreign key not listed in enforcement: "
        + repr(orders_modes)
    )
    for name, mode in fk_entries.items():
        assert mode == "test", (
            "foreign key " + repr(name) + " has mode " + repr(mode) + ", expected 'test'"
        )