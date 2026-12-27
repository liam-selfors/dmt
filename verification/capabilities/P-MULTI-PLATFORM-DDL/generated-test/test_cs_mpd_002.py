# hotdocs-criterion: sha256:4bf8804a2dc8ddebeb750af2a5e3a42266aa661d40b4b051563d3f039806b0b8
"""CS-MPD-002: on a synapse target, an offline plan renders no FOREIGN KEY
and lists the orders-to-customer foreign key with enforcement mode "test"."""

import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root):
    project_dir = str(root)
    _write(os.path.join(project_dir, "dmt_project.yml"),
           "name: shop\nconfig-version: 1\n")
    dev_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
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
    )
    models = os.path.join(project_dir, "models")
    os.makedirs(models)
    _write(
        os.path.join(models, "shop.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    description: Customers\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string(320)\n"
        "        nullable: false\n"
        "      - name: created_at\n"
        "        type: timestamp_tz\n"
        "  - name: orders\n"
        "    description: Orders\n"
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
    return project_dir


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path, capsys):
    project_dir = _make_project(tmp_path)

    rc = deploy_task.main(
        ["plan", "--offline", "--project-dir", project_dir,
         "--profiles-dir", project_dir]
    )
    out = capsys.readouterr()
    output = out.out + out.err
    assert rc == 0, output

    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path), output
    with open(plan_path, encoding="utf-8") as fh:
        plan = json.load(fh)

    assert field(plan, "adapter_type") == "synapse"

    steps = field(plan, "steps")
    assert steps, "plan has no steps"
    statements = [field(s, "sql") or "" for s in steps]
    # Both tables are created.
    joined = "\n".join(statements).upper()
    assert "CUSTOMER" in joined and "ORDERS" in joined

    for sql in statements:
        assert "FOREIGN KEY" not in sql.upper(), sql

    sql_path = os.path.join(project_dir, "target", "plan.sql")
    if os.path.isfile(sql_path):
        with open(sql_path, encoding="utf-8") as fh:
            assert "FOREIGN KEY" not in fh.read().upper()

    enforcement = field(plan, "enforcement")
    orders_keys = [k for k in enforcement if k.split(".")[-1] == "orders"]
    assert orders_keys, enforcement
    orders_modes = enforcement[orders_keys[0]]

    fk_entries = {
        name: mode for name, mode in orders_modes.items()
        if "customer" in name.lower()
    }
    assert fk_entries, orders_modes
    assert all(mode == "test" for mode in fk_entries.values()), orders_modes