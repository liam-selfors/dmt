# hotdocs-criterion: sha256:6a691bfa9b8ce8420f553c0dd3a5cb4cf5d9cce845e4e97a8fe111e75cea45f1
import json
from pathlib import Path

import pytest

import deploy_task

sqlglot = pytest.importorskip("sqlglot")


ADAPTERS = [
    "snowflake",
    "bigquery",
    "redshift",
    "databricks",
    "sqlserver",
    "synapse",
    "fabric",
    "postgres",
    "oracle",
    "duckdb",
]

SQLGLOT_DIALECT = {
    "snowflake": "snowflake",
    "bigquery": "bigquery",
    "redshift": "redshift",
    "databricks": "databricks",
    "sqlserver": "tsql",
    "synapse": "tsql",
    "fabric": "tsql",
    "postgres": "postgres",
    "oracle": "oracle",
    "duckdb": "duckdb",
}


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
    "      - name: name\n"
    "        type: string(100)\n"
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


def build_project(root):
    project = Path(root)
    (project / "models").mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "models" / "shop.yml").write_text(MODEL)

    duckdb_path = str((project / "dev.duckdb").resolve())
    lines = [
        "shop:",
        "  target: dev",
        "  outputs:",
        "    dev:",
        "      type: duckdb",
        "      path: " + json.dumps(duckdb_path),
        "      schema: main",
    ]
    for adapter in ADAPTERS:
        if adapter == "duckdb":
            continue
        lines.append("    " + adapter + ":")
        lines.append("      type: " + adapter)
        lines.append("      schema: main")
    (project / "profiles.yml").write_text("\n".join(lines) + "\n")
    return project


def target_name(adapter):
    return "dev" if adapter == "duckdb" else adapter


def is_exempt(adapter, sql):
    if adapter not in ("synapse", "fabric"):
        return False
    upper = sql.upper()
    return upper.lstrip().startswith("CREATE TABLE") and "NOT ENFORCED" in upper


def find_create_index(steps, entity):
    uid = "entity.shop." + entity
    for pos, step in enumerate(steps):
        kind = field(step, "kind")
        if kind != "create_table":
            continue
        step_uid = field(step, "unique_id")
        rel = field(step, "relation_key") or ""
        if step_uid == uid or str(rel).lower().split(".")[-1] == entity:
            idx = field(step, "index")
            return idx if isinstance(idx, int) else pos
    return None


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_offline_plan_for_every_adapter(adapter, tmp_path, monkeypatch):
    project = build_project(tmp_path / "proj")
    monkeypatch.chdir(project)

    argv = [
        "plan",
        "--offline",
        "--target",
        target_name(adapter),
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(project),
    ]
    code = deploy_task.main(argv)
    assert code == 0, "dmt plan --offline --target " + target_name(adapter) + " exited " + repr(code)

    plan_path = project / "target" / "plan.json"
    assert plan_path.is_file(), "plan.json was not written"
    plan = json.loads(plan_path.read_text())
    steps = field(plan, "steps")
    assert steps, "plan has no steps"

    read = SQLGLOT_DIALECT[adapter]
    for step in steps:
        sql = field(step, "sql")
        if not sql or not str(sql).strip():
            continue
        sql = str(sql)
        if is_exempt(adapter, sql):
            continue
        try:
            parsed = sqlglot.parse(sql, read=read)
        except Exception as exc:  # noqa: BLE001
            pytest.fail(
                "statement does not parse in dialect " + read + ": " + repr(sql) + " (" + str(exc) + ")"
            )
        assert any(p is not None for p in parsed), "empty parse for " + repr(sql)

    customer_idx = find_create_index(steps, "customer")
    orders_idx = find_create_index(steps, "orders")
    assert customer_idx is not None, "no create_table step for customer"
    assert orders_idx is not None, "no create_table step for orders"
    assert customer_idx < orders_idx, "customer must be created before orders"