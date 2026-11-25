# hotdocs-criterion: sha256:1a0c047b098f5b660af8dfa7d9ac1aba2b91f929898035e4f159a20ea059e1ac
import json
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
    "      - name: customer_name\n"
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: ref('customer')\n"
)

MISSING_COLUMN = (
    "      - name: missing_id\n"
    "        type: bigint\n"
    "        references: ref('missing_entity')\n"
)


def write_project(project_dir, model_text):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(model_text)


def create_table_relations(text):
    return re.findall(r"CREATE TABLE\s+([^\s(]+)", text)


def test_plan_writes_artifacts_and_prints_ordered_sql_and_summary(tmp_path, capsys):
    project_dir = tmp_path / "shop"
    write_project(project_dir, MODEL_BASE)

    rc = deploy_task.main(
        ["plan", "--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]
    )
    captured = capsys.readouterr()
    out = captured.out

    assert rc == 0, out + captured.err
    assert (project_dir / "target" / "plan.json").is_file()
    assert (project_dir / "target" / "plan.sql").is_file()

    assert "CREATE TABLE" in out
    relations = create_table_relations(out)
    customer_idx = [
        i for i, r in enumerate(relations)
        if r.strip('"').lower().split(".")[-1].strip('"') == "customer"
    ]
    orders_idx = [
        i for i, r in enumerate(relations)
        if r.strip('"').lower().split(".")[-1].strip('"') == "orders"
    ]
    assert customer_idx, out
    assert orders_idx, out
    assert customer_idx[0] < orders_idx[0], out

    plan_pos = out.find("Plan: ")
    assert plan_pos >= 0, out
    assert "to add" in out[plan_pos:], out
    assert out.find("CREATE TABLE") < plan_pos


def test_plan_returns_1_on_unresolved_reference(tmp_path, capsys):
    project_dir = tmp_path / "shop"
    write_project(project_dir, MODEL_BASE + MISSING_COLUMN)

    rc = deploy_task.main(
        ["plan", "--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]
    )
    capsys.readouterr()
    assert rc == 1