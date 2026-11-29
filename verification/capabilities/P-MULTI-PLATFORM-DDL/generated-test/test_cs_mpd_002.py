# hotdocs-criterion: sha256:ea3245a8d07a0b53180784b6208c3eb91e48d437c9a4742534dc9ee82f1d7e29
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


def _write_project(root):
    root = Path(root)
    (root / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    duck_path = str(root / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(duck_path) + "\n"
        "      schema: main\n"
        "    syn:\n"
        "      type: synapse\n"
        "      schema: main\n"
    )
    (root / "profiles.yml").write_text(profiles)
    (root / "models").mkdir()
    (root / "models" / "shop.yml").write_text(MODEL)


def _mode_of(value):
    if isinstance(value, dict):
        for key in ("mode", "enforcement"):
            if key in value:
                return value[key]
        return None
    if isinstance(value, str):
        return value
    return getattr(value, "mode", None)


def test_cs_mpd_002_synapse_plan_has_no_foreign_key_and_lists_fk_as_test(tmp_path, capsys):
    _write_project(tmp_path)
    d = str(tmp_path)

    code = deploy_task.main(
        ["plan", "--offline", "--target", "syn", "--project-dir", d, "--profiles-dir", d]
    )
    out = capsys.readouterr()
    assert code == 0, out.out + out.err

    plan_path = tmp_path / "target" / "plan.json"
    assert plan_path.is_file(), "plan.json was not written"
    plan = json.loads(plan_path.read_text())

    steps = field(plan, "steps")
    assert steps, "the plan has no steps"
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), sql

    sql_path = tmp_path / "target" / "plan.sql"
    if sql_path.is_file():
        assert "FOREIGN KEY" not in sql_path.read_text().upper()

    enforcement = field(plan, "enforcement")
    orders_keys = [
        k for k in enforcement
        if k.split(".")[-1] == "orders" and k.startswith("entity.")
    ]
    assert orders_keys, "orders missing from enforcement: " + repr(enforcement)
    orders_modes = enforcement[orders_keys[0]]
    assert isinstance(orders_modes, dict), repr(orders_modes)

    fk_entries = {
        name: _mode_of(value)
        for name, value in orders_modes.items()
        if "customer" in name.lower() and not name.lower().startswith("pk")
    }
    assert fk_entries, "no orders-to-customer foreign key listed: " + repr(orders_modes)
    assert any(mode == "test" for mode in fk_entries.values()), repr(fk_entries)