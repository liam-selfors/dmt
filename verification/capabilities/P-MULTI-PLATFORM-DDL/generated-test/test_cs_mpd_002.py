# hotdocs-criterion: sha256:3a6c3cc6cc37cd08f24d6178158745b4adcb14978324e8c856066a12d1415f50
import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(d):
    _write(os.path.join(d, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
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
    _write(os.path.join(d, "profiles.yml"), profiles)
    os.makedirs(os.path.join(d, "models"), exist_ok=True)
    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - {name: id, type: bigint, primary_key: true}\n"
        "      - {name: email, type: string(320)}\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - {name: id, type: bigint, primary_key: true}\n"
        "      - {name: customer_id, type: bigint, nullable: false, references: \"ref('customer')\"}\n"
        "      - {name: amount, type: \"decimal(12,2)\"}\n"
    )
    _write(os.path.join(d, "models", "shop.yml"), model)


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path, capsys):
    d = str(tmp_path)
    _make_project(d)

    code = deploy_task.main(
        ["plan", "--offline", "--target", "synapse",
         "--project-dir", d, "--profiles-dir", d]
    )
    out = capsys.readouterr()
    assert code == 0, "plan exited " + repr(code) + "\n" + out.out + "\n" + out.err

    plan_path = os.path.join(d, "target", "plan.json")
    assert os.path.isfile(plan_path), "plan.json not written"
    with open(plan_path, encoding="utf-8") as fh:
        plan = json.load(fh)

    assert field(plan, "adapter_type") == "synapse"

    steps = field(plan, "steps")
    assert steps, "plan has no steps"
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), "statement contains FOREIGN KEY: " + sql

    plan_sql_path = os.path.join(d, "target", "plan.sql")
    if os.path.isfile(plan_sql_path):
        with open(plan_sql_path, encoding="utf-8") as fh:
            assert "FOREIGN KEY" not in fh.read().upper()

    enforcement = field(plan, "enforcement")
    orders_keys = [k for k in enforcement if k.split(".")[-1] == "orders"]
    assert orders_keys, "orders missing from plan enforcement: " + repr(enforcement)
    modes = enforcement[orders_keys[0]]

    fk_names = [n for n in modes if n.lower().startswith("fk")]
    if not fk_names:
        fk_names = [n for n in modes if "customer" in n.lower()]
    assert fk_names, "no orders-to-customer foreign key in enforcement: " + repr(modes)
    assert any(modes[n] == "test" for n in fk_names), (
        "foreign key enforcement is not test: " + repr(modes)
    )