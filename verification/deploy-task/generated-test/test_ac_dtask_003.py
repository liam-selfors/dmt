# hotdocs-criterion: sha256:c3c60b3e6987675d5d33a3454a4a9b9f265e2856077a1235833b39f99d609735
import re
from pathlib import Path

import deploy_task


MODEL_OK = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: ref('customer')\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
)

MODEL_BROKEN = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: ref('customer')\n"
    "      - name: missing_id\n"
    "        type: bigint\n"
    "        references: ref('missing_entity')\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
)


def _make_project(root):
    project = root / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(root / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_OK, encoding="utf-8")
    return project


def _create_table_index(out, name):
    lines = out.splitlines()
    pattern = re.compile(r"CREATE TABLE\s+[^\s(]*\b" + re.escape(name) + r"\b", re.IGNORECASE)
    for i, line in enumerate(lines):
        if pattern.search(line):
            return i
    return None


def test_ac_dtask_003_plan_writes_artifacts_and_reports(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _make_project(tmp_path)
    directory = str(project)

    rc = deploy_task.main(["plan", "--project-dir", directory])
    captured = capsys.readouterr()
    out = captured.out

    assert rc == 0, out + captured.err
    assert (project / "target" / "plan.json").is_file()
    assert (project / "target" / "plan.sql").is_file()

    assert "CREATE TABLE" in out
    i_customer = _create_table_index(out, "customer")
    i_orders = _create_table_index(out, "orders")
    assert i_customer is not None, out
    assert i_orders is not None, out
    assert i_customer < i_orders, out

    assert "Plan: " in out
    assert "to add" in out

    # Now add a reference to a missing entity: plan must fail with 1.
    (project / "models" / "shop.yml").write_text(MODEL_BROKEN, encoding="utf-8")
    rc2 = deploy_task.main(["plan", "--project-dir", directory])
    capsys.readouterr()
    assert rc2 == 1