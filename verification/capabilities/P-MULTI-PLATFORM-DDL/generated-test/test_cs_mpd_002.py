# hotdocs-criterion: sha256:41cb6919b2d83802e8a5b42a3d2961f78240287db8b43af9795bdcc4e9bfd210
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


def _make_project(project_dir):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    duckdb_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: synapse\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(duckdb_path) + "\n"
        "      schema: main\n"
        "    synapse:\n"
        "      type: synapse\n"
        "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string(320)\n"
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


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path, monkeypatch):
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _make_project(project_dir)
    monkeypatch.chdir(project_dir)

    rc = deploy_task.main(
        [
            "plan",
            "--offline",
            "--project-dir",
            project_dir,
            "--profiles-dir",
            project_dir,
        ]
    )
    assert rc == 0, "dmt plan --offline exited " + repr(rc)

    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path), "plan.json was not written"
    with open(plan_path, encoding="utf-8") as fh:
        plan = json.load(fh)

    assert field(plan, "adapter_type") == "synapse"

    steps = field(plan, "steps")
    assert steps, "the plan has no steps"
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), (
            "statement contains FOREIGN KEY: " + sql
        )

    enforcement = field(plan, "enforcement")
    orders_ids = [uid for uid in enforcement if uid.split(".")[-1] == "orders"]
    assert orders_ids, "orders is missing from the plan's enforcement: " + repr(
        sorted(enforcement)
    )
    orders_modes = enforcement[orders_ids[0]]
    fk_names = [
        name
        for name in orders_modes
        if "customer" in name.lower() and not name.lower().startswith("pk")
    ]
    assert fk_names, (
        "the orders-to-customer foreign key is not listed: " + repr(orders_modes)
    )
    for name in fk_names:
        assert orders_modes[name] == "test", (
            "foreign key " + name + " has mode " + repr(orders_modes[name])
        )