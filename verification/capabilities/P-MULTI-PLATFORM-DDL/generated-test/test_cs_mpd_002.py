# hotdocs-criterion: sha256:eecd5f8c525d3249363cf6f6824ceb5468027698f77689c89b94d299c65419aa
import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(d):
    project_dir = str(d)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    duck_path = os.path.join(os.path.abspath(project_dir), "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(duck_path) + "\n"
        "      schema: main\n"
        "    syn:\n"
        "      type: synapse\n"
        "      schema: main\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(profiles)
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    description: \"Customers\"\n"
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
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as f:
        f.write(model)
    return project_dir


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path, capsys):
    project_dir = _write_project(tmp_path)
    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--target",
            "syn",
            "--project-dir",
            project_dir,
            "--profiles-dir",
            project_dir,
        ]
    )
    out = capsys.readouterr()
    assert code == 0, out.out + out.err

    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path)
    with open(plan_path) as f:
        plan = json.load(f)

    steps = field(plan, "steps")
    assert steps, "plan has no steps"
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), sql

    sql_path = os.path.join(project_dir, "target", "plan.sql")
    if os.path.isfile(sql_path):
        with open(sql_path) as f:
            assert "FOREIGN KEY" not in f.read().upper()

    enforcement = field(plan, "enforcement")
    orders_key = "entity.shop.orders"
    if orders_key not in enforcement:
        matches = [k for k in enforcement if k.split(".")[-1] == "orders"]
        assert matches, "orders missing from enforcement: " + repr(enforcement)
        orders_key = matches[0]
    modes = enforcement[orders_key]

    fk_entries = {
        name: mode
        for name, mode in modes.items()
        if name.lower().startswith("fk") or "customer" in name.lower()
    }
    assert fk_entries, "no orders-to-customer foreign key listed: " + repr(modes)
    for name, mode in fk_entries.items():
        assert mode == "test", name + " has mode " + repr(mode)