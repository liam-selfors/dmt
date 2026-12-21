# hotdocs-criterion: sha256:ea71831a734a4cc0ebbcbb2c2dab8dd19564790ec3f9fb5568ab0a578582288f
"""CS-MPD-002: on a synapse target, the orders-to-customer foreign key is
never rendered as FOREIGN KEY DDL and the plan lists it with enforcement
mode "test"."""

import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root):
    _write(
        os.path.join(root, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    _write(
        os.path.join(root, "profiles.yml"),
        "shop:\n"
        "  target: synapse\n"
        "  outputs:\n"
        "    synapse:\n"
        "      type: synapse\n"
        "      schema: main\n",
    )
    _write(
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


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path, capsys):
    root = str(tmp_path / "project")
    os.makedirs(root)
    _make_project(root)

    code = deploy_task.main(
        ["plan", "--offline", "--project-dir", root, "--profiles-dir", root]
    )
    out = capsys.readouterr()
    assert code == 0, "plan failed: " + out.out + out.err

    plan_path = os.path.join(root, "target", "plan.json")
    assert os.path.isfile(plan_path), "plan.json was not written"
    with open(plan_path, encoding="utf-8") as fh:
        plan = json.load(fh)

    steps = field(plan, "steps")
    assert steps, "the plan has no steps"

    # No statement contains FOREIGN KEY.
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), (
            "statement contains FOREIGN KEY: " + sql
        )
    plan_sql_path = os.path.join(root, "target", "plan.sql")
    if os.path.isfile(plan_sql_path):
        with open(plan_sql_path, encoding="utf-8") as fh:
            assert "FOREIGN KEY" not in fh.read().upper()

    # Both tables are created.
    kinds = [field(s, "kind") for s in steps]
    assert kinds.count("create_table") >= 2

    # The plan lists the orders-to-customer foreign key with mode "test".
    enforcement = field(plan, "enforcement")
    orders_id = "entity.shop.orders"
    customer_id = "entity.shop.customer"
    assert orders_id in enforcement, (
        "orders missing from enforcement: " + repr(enforcement)
    )
    orders_modes = enforcement[orders_id]
    test_names = [n for n, m in orders_modes.items() if m == "test"]
    assert test_names, (
        "no constraint of orders has mode test: " + repr(orders_modes)
    )
    assert any(
        "customer" in n.lower() or "fk" in n.lower() for n in test_names
    ), "the foreign key to customer is not listed as test: " + repr(orders_modes)

    # The customer entity has only its primary key, which synapse declares
    # informationally, so nothing there is the foreign key.
    if customer_id in enforcement:
        assert all(m != "test" for m in enforcement[customer_id].values()), (
            repr(enforcement[customer_id])
        )