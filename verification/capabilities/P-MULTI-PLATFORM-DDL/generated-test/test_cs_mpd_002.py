# hotdocs-criterion: sha256:3469d62229629d8f5cb92bda7fb6d38f0121226c4942c72a94e00e2820f73f96
"""CS-MPD-002: a synapse offline plan declares no FOREIGN KEY and lists the
orders-to-customer foreign key with enforcement mode "test"."""

import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YML = (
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


def _write_project(project_dir):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    duckdb_path = os.path.join(project_dir, "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(duckdb_path) + "\n"
        "      schema: main\n"
        "    synapse:\n"
        "      type: synapse\n"
        "      schema: main\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)
    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir)
    with open(os.path.join(models_dir, "shop.yml"), "w") as fh:
        fh.write(MODEL_YML)


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path, monkeypatch, capsys):
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _write_project(project_dir)
    monkeypatch.chdir(project_dir)

    rc = deploy_task.main([
        "plan", "--offline", "--target", "synapse",
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ])
    out = capsys.readouterr()
    assert rc == 0, "plan exited " + repr(rc) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path), "plan.json was not written"
    with open(plan_path) as fh:
        plan = json.load(fh)

    steps = field(plan, "steps")
    assert steps, "the plan has no steps"
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), "statement contains FOREIGN KEY: " + sql

    sql_path = os.path.join(project_dir, "target", "plan.sql")
    if os.path.isfile(sql_path):
        with open(sql_path) as fh:
            assert "FOREIGN KEY" not in fh.read().upper()

    # Both tables are planned.
    uids = {field(s, "unique_id") for s in steps}
    assert "entity.shop.customer" in uids
    assert "entity.shop.orders" in uids

    enforcement = field(plan, "enforcement")
    orders_key = None
    for uid in enforcement:
        if uid == "entity.shop.orders" or uid.endswith(".orders"):
            orders_key = uid
            break
    assert orders_key is not None, "orders missing from plan enforcement: " + repr(enforcement)
    orders_modes = enforcement[orders_key]

    fk_entries = [
        (name, mode) for name, mode in orders_modes.items()
        if "customer" in name.lower()
    ]
    assert fk_entries, (
        "no orders-to-customer foreign key listed in enforcement: " + repr(orders_modes)
    )
    assert any(mode == "test" for _, mode in fk_entries), (
        "orders-to-customer foreign key is not in mode test: " + repr(fk_entries)
    )