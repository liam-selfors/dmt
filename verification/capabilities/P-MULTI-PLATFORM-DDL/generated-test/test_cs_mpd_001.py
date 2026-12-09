# hotdocs-criterion: sha256:b7cc8f17168daa4e8cfa4ccc205674bc26480e39a8b77e5d7c9b2c56d0e5e421
"""CS-MPD-001: one model plans offline for every adapter type.

Given a project with entities "customer" and "orders" (orders references
customer) and a profile with one target for each of the ten adapter types,
when "dmt plan --offline --target <t>" runs for each target, then every run
exits 0, every rendered statement parses with sqlglot in that target's
dialect (except synapse and fabric CREATE TABLE statements containing
NOT ENFORCED), and "customer" is created before "orders".
"""

import json
import os

import pytest
import sqlglot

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

# adapter type -> target name in profiles.yml
TARGET_NAMES = {a: ("dev" if a == "duckdb" else a) for a in ADAPTERS}

# adapter type -> sqlglot dialect name
SQLGLOT_DIALECTS = {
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


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "        nullable: false\n"
    "      - name: email\n"
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "        nullable: false\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
)


def _profiles_yml(project_dir):
    lines = [
        "shop:",
        "  target: dev",
        "  outputs:",
    ]
    for adapter in ADAPTERS:
        name = TARGET_NAMES[adapter]
        lines.append("    " + name + ":")
        lines.append("      type: " + adapter)
        if adapter == "duckdb":
            # A JSON string is a valid YAML double-quoted scalar.
            lines.append(
                "      path: " + json.dumps(os.path.join(project_dir, "dev.duckdb"))
            )
        lines.append("      schema: main")
    return "\n".join(lines) + "\n"


@pytest.fixture(scope="module")
def project_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("cs_mpd_001_project")
    d_str = str(d)
    (d / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (d / "profiles.yml").write_text(_profiles_yml(d_str))
    (d / "models").mkdir()
    (d / "models" / "shop.yml").write_text(MODEL_YML)
    return d_str


def _run_plan(project_dir, target_name):
    argv = [
        "plan",
        "--offline",
        "--target",
        target_name,
        "--project-dir",
        project_dir,
        "--profiles-dir",
        project_dir,
    ]
    return deploy_task.main(argv)


def _table_name(step):
    rel = field(step, "relation_key")
    if rel is None:
        return None
    return str(rel).split(".")[-1].lower()


def _exempt(adapter, sql):
    if adapter not in ("synapse", "fabric"):
        return False
    upper = sql.upper().lstrip()
    return upper.startswith("CREATE TABLE") and "NOT ENFORCED" in upper


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_offline_plan_renders_parseable_ddl_in_dependency_order(
    project_dir, adapter, capsys
):
    target_name = TARGET_NAMES[adapter]
    plan_path = os.path.join(project_dir, "target", "plan.json")
    if os.path.exists(plan_path):
        os.remove(plan_path)

    code = _run_plan(project_dir, target_name)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == 0, (
        "dmt plan --offline --target " + target_name + " exited "
        + repr(code) + "; output:\n" + output
    )

    assert os.path.isfile(plan_path), "plan.json not written for " + target_name
    with open(plan_path, encoding="utf-8") as fh:
        plan = json.load(fh)

    adapter_type = field(plan, "adapter_type")
    assert adapter_type == adapter

    steps = field(plan, "steps")
    assert steps, "plan for " + target_name + " has no steps"

    # Every rendered statement parses with sqlglot in the target's dialect.
    read = SQLGLOT_DIALECTS[adapter]
    for step in steps:
        sql = field(step, "sql")
        if sql is None or not str(sql).strip():
            continue
        sql = str(sql)
        if _exempt(adapter, sql):
            continue
        try:
            parsed = sqlglot.parse(sql, read=read)
        except Exception as exc:  # sqlglot.errors.ParseError and friends
            pytest.fail(
                "statement does not parse as " + read + " for target "
                + target_name + ": " + repr(sql) + "\n" + str(exc)
            )
        assert any(p is not None for p in parsed), (
            "statement parsed to nothing as " + read + ": " + repr(sql)
        )

    # "customer" is created before "orders".
    create_positions = {}
    for position, step in enumerate(steps):
        kind = field(step, "kind")
        if kind != "create_table":
            continue
        table = _table_name(step)
        if table is not None and table not in create_positions:
            create_positions[table] = position

    assert "customer" in create_positions, (
        "no create_table step for customer on " + target_name
    )
    assert "orders" in create_positions, (
        "no create_table step for orders on " + target_name
    )
    assert create_positions["customer"] < create_positions["orders"], (
        "orders is created before customer on " + target_name
    )