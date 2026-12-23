# hotdocs-criterion: sha256:fd52b78109d9f54b961d23b2f411cf18b0c8ad073a9bf117618f6e330419bbf2
import os
import re
from pathlib import Path

import deploy_task


MODEL_BASE = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: name\n"
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
)

MISSING_COLUMN = (
    "      - name: other_id\n"
    "        type: bigint\n"
    "        references: \"ref('missing_entity')\"\n"
)


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str((tmp_path / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_BASE, encoding="utf-8")
    return project


def _create_table_index(out, name):
    pattern = re.compile(r"CREATE TABLE\s+\S*\b" + re.escape(name) + r"\b")
    m = pattern.search(out)
    return m.start() if m else -1


def test_ac_dtask_003_plan_writes_artifacts_and_orders_tables(tmp_path, monkeypatch, capsys):
    project = _make_project(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project))
    monkeypatch.delenv("DMT_TARGET", raising=False)

    rc = deploy_task.main(["plan", "--project-dir", str(project)])
    captured = capsys.readouterr()
    out = captured.out

    assert rc == 0, "stdout:\n" + out + "\nstderr:\n" + captured.err
    assert (project / "target" / "plan.json").is_file()
    assert (project / "target" / "plan.sql").is_file()

    assert "CREATE TABLE" in out
    i_customer = _create_table_index(out, "customer")
    i_orders = _create_table_index(out, "orders")
    assert i_customer >= 0, out
    assert i_orders >= 0, out
    assert i_customer < i_orders, out

    plan_lines = [line for line in out.splitlines() if "Plan: " in line]
    assert plan_lines, out
    assert any("to add" in line for line in plan_lines), out

    # Add a reference to a missing entity: compile fails, plan returns 1.
    (project / "models" / "shop.yml").write_text(
        MODEL_BASE + MISSING_COLUMN, encoding="utf-8"
    )
    rc2 = deploy_task.main(["plan", "--project-dir", str(project)])
    captured2 = capsys.readouterr()
    assert rc2 == 1, "stdout:\n" + captured2.out + "\nstderr:\n" + captured2.err