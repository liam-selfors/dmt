# hotdocs-criterion: sha256:e19f886500e91a9852fb77bcf493855d08135a1bb331b0067d9a11d0be015025
"""CS-MPD-002: a synapse offline plan declares no FOREIGN KEY and lists the
orders-to-customer foreign key with enforcement mode "test"."""

import json
import os

import conformance_task  # noqa: F401
import deploy_task
import dialect_bigquery  # noqa: F401
import dialect_core  # noqa: F401
import dialect_databricks  # noqa: F401
import dialect_duckdb  # noqa: F401
import dialect_oracle  # noqa: F401
import dialect_postgres  # noqa: F401
import dialect_redshift  # noqa: F401
import dialect_registry  # noqa: F401
import dialect_snowflake  # noqa: F401
import dialect_tsql  # noqa: F401
import migration_planner  # noqa: F401


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(project_dir):
    project_dir = os.path.abspath(project_dir)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    duckdb_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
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
    return project_dir


def test_cs_mpd_002_synapse_plan_has_no_foreign_key_and_lists_fk_as_test(tmp_path, capsys):
    project_dir = _make_project(str(tmp_path / "shop"))

    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--target",
            "synapse",
            "--project-dir",
            project_dir,
            "--profiles-dir",
            project_dir,
        ]
    )
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == 0, "dmt plan --offline exited " + repr(code) + ":\n" + output

    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path), "plan.json was not written:\n" + output
    with open(plan_path, encoding="utf-8") as fh:
        plan = json.load(fh)

    assert field(plan, "adapter_type") == "synapse"

    steps = field(plan, "steps")
    assert steps, "the plan has no steps"

    # No statement contains FOREIGN KEY.
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), (
            "step " + repr(field(step, "description")) + " contains FOREIGN KEY: " + repr(sql)
        )
    sql_path = os.path.join(project_dir, "target", "plan.sql")
    if os.path.isfile(sql_path):
        with open(sql_path, encoding="utf-8") as fh:
            assert "FOREIGN KEY" not in fh.read().upper()

    # The orders table is still created.
    assert any(
        "orders" in (field(step, "sql") or "").lower()
        and "create table" in (field(step, "sql") or "").lower()
        for step in steps
    ), "no CREATE TABLE for orders"

    # The plan lists the orders-to-customer foreign key with mode "test".
    enforcement = field(plan, "enforcement")
    orders_keys = [
        k for k in enforcement
        if k == "entity.shop.orders" or k.split(".")[-1] == "orders"
    ]
    assert orders_keys, "orders missing from enforcement: " + repr(enforcement)
    orders_modes = enforcement[orders_keys[0]]

    fk_names = [
        name for name in orders_modes
        if name.lower().startswith("fk") or "customer" in name.lower()
    ]
    assert fk_names, "no foreign key for orders in enforcement: " + repr(orders_modes)
    assert any(orders_modes[name] == "test" for name in fk_names), (
        "orders-to-customer foreign key not in mode test: " + repr(orders_modes)
    )