# hotdocs-criterion: sha256:d1bd7c9adecf0eddce01ba9da387bb7bebf148f165fcf1558247c5d8778d5bd2
import json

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


def target_name(adapter):
    # The duckdb target is the profile's default "dev" output, so the
    # profile holds exactly one target per adapter type.
    return "dev" if adapter == "duckdb" else adapter


def write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )

    duckdb_path = str((project_dir / "dev.duckdb").resolve())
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
    (project_dir / "profiles.yml").write_text("\n".join(lines) + "\n")

    models = project_dir / "models"
    models.mkdir()
    model_lines = [
        "version: 1",
        "entities:",
        "  - name: customer",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: email",
        "        type: string(320)",
        "        nullable: false",
        "  - name: orders",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: customer_id",
        "        type: bigint",
        "        nullable: false",
        "        references: \"ref('customer')\"",
        "      - name: amount",
        "        type: \"decimal(12,2)\"",
    ]
    (models / "shop.yml").write_text("\n".join(model_lines) + "\n")


def is_exempt(adapter, sql):
    if adapter not in ("synapse", "fabric"):
        return False
    upper = sql.strip().upper()
    return upper.startswith("CREATE TABLE") and "NOT ENFORCED" in upper


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_offline_plan_renders_parseable_ddl_in_dependency_order(tmp_path, capsys, adapter):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    write_project(project_dir)

    argv = [
        "plan",
        "--offline",
        "--target",
        target_name(adapter),
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == 0, "dmt plan --offline for " + adapter + " exited " + repr(code) + ":\n" + output

    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), "no plan.json written for " + adapter + ":\n" + output
    plan = json.loads(plan_path.read_text())

    steps = field(plan, "steps")
    assert steps, "plan for " + adapter + " has no steps"

    dialect = SQLGLOT_DIALECT[adapter]
    failures = []
    for step in steps:
        sql = field(step, "sql")
        if sql is None or not str(sql).strip():
            continue
        sql = str(sql)
        if is_exempt(adapter, sql):
            continue
        try:
            parsed = sqlglot.parse(sql, read=dialect)
        except Exception as exc:  # sqlglot.errors.ParseError and friends
            failures.append(sql + "\n  -> " + type(exc).__name__ + ": " + str(exc))
            continue
        if not [p for p in parsed if p is not None]:
            failures.append(sql + "\n  -> parsed to nothing")
    assert not failures, (
        "statements for " + adapter + " that sqlglot (" + dialect + ") cannot parse:\n"
        + "\n\n".join(failures)
    )

    customer_index = None
    orders_index = None
    for position, step in enumerate(steps):
        if field(step, "kind") != "create_table":
            continue
        uid = field(step, "unique_id")
        if uid == "entity.shop.customer" and customer_index is None:
            customer_index = position
        elif uid == "entity.shop.orders" and orders_index is None:
            orders_index = position
    assert customer_index is not None, "no create_table step for customer on " + adapter
    assert orders_index is not None, "no create_table step for orders on " + adapter
    assert customer_index < orders_index, (
        "customer must be created before orders on " + adapter
    )