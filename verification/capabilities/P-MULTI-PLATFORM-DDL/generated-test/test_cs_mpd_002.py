# hotdocs-criterion: sha256:fb7f4146bcf20d035e4d9719f78a629f8a09c582cc6b5eb15562f1c4448c61b5
import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL = (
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
    "        type: \"decimal(12,2)\"\n"
)


def _write_project(d):
    with open(os.path.join(d, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    duck_path = os.path.join(d, "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(duck_path) + "\n"
        "      schema: main\n"
        "    synapse:\n"
        "      type: synapse\n"
        "      schema: main\n"
    )
    with open(os.path.join(d, "profiles.yml"), "w") as f:
        f.write(profiles)
    os.makedirs(os.path.join(d, "models"), exist_ok=True)
    with open(os.path.join(d, "models", "shop.yml"), "w") as f:
        f.write(MODEL)


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path, capsys):
    d = str(tmp_path)
    _write_project(d)

    code = deploy_task.main(
        ["plan", "--offline", "--target", "synapse",
         "--project-dir", d, "--profiles-dir", d]
    )
    out = capsys.readouterr()
    output = out.out + out.err
    assert code == 0, output

    plan_path = os.path.join(d, "target", "plan.json")
    assert os.path.isfile(plan_path), output
    with open(plan_path) as f:
        plan = json.load(f)

    assert plan["adapter_type"] == "synapse"

    steps = plan["steps"]
    assert steps, "plan has no steps"
    for step in steps:
        sql = step["sql"] or ""
        assert "FOREIGN KEY" not in sql.upper(), sql

    sql_path = os.path.join(d, "target", "plan.sql")
    if os.path.isfile(sql_path):
        with open(sql_path) as f:
            assert "FOREIGN KEY" not in f.read().upper()

    enforcement = plan["enforcement"]
    orders_ids = [uid for uid in enforcement if uid.split(".")[-1] == "orders"]
    assert orders_ids, enforcement
    modes = enforcement[orders_ids[0]]
    fk_names = [n for n in modes if "customer" in n.lower()]
    assert fk_names, modes
    assert all(modes[n] == "test" for n in fk_names), modes