# hotdocs-criterion: sha256:65e08054aa2df5f084173a92550a027de785abb6dc0854bb4bfde76d429dc1ab
import json
import os

import pytest

import conformance_task
import deploy_task
import dialect_bigquery
import dialect_core
import dialect_databricks
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_registry
import dialect_snowflake
import dialect_tsql
import migration_planner

sqlglot = pytest.importorskip("sqlglot")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# target name -> adapter type
TARGETS = {
    "snowflake": "snowflake",
    "bigquery": "bigquery",
    "redshift": "redshift",
    "databricks": "databricks",
    "sqlserver": "sqlserver",
    "synapse": "synapse",
    "fabric": "fabric",
    "postgres": "postgres",
    "oracle": "oracle",
    "dev": "duckdb",
}


def sqlglot_dialect(adapter):
    mapping = {
        "snowflake": "snowflake",
        "bigquery": "bigquery",
        "redshift": "redshift",
        "databricks": "databricks",
        "sqlserver": "tsql",
        "synapse": "tsql",
        "postgres": "postgres",
        "oracle": "oracle",
        "duckdb": "duckdb",
    }
    if adapter == "fabric":
        try:
            from sqlglot.dialects.dialect import Dialect

            Dialect.get_or_raise("fabric")
            return "fabric"
        except Exception:
            return "tsql"
    return mapping[adapter]


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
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
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "        nullable: false\n"
)


def write_project(project_dir):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    os.makedirs(os.path.join(project_dir, "models"))
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as f:
        f.write(MODEL_YML)
    db_path = os.path.join(os.path.abspath(project_dir), "dev.duckdb")
    lines = ["shop:\n", "  target: dev\n", "  outputs:\n"]
    lines.append("    dev:\n")
    lines.append("      type: duckdb\n")
    lines.append("      path: " + json.dumps(db_path) + "\n")
    lines.append("      schema: main\n")
    for name, adapter in TARGETS.items():
        if name == "dev":
            continue
        lines.append("    " + name + ":\n")
        lines.append("      type: " + adapter + "\n")
        lines.append("      schema: main\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write("".join(lines))


def test_cs_mpd_001_offline_plan_for_every_adapter(tmp_path, capsys):
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    write_project(project_dir)
    plan_path = os.path.join(project_dir, "target", "plan.json")

    for target, adapter in TARGETS.items():
        if os.path.exists(plan_path):
            os.remove(plan_path)
        code = deploy_task.main(
            [
                "plan",
                "--offline",
                "--target",
                target,
                "--project-dir",
                project_dir,
                "--profiles-dir",
                project_dir,
            ]
        )
        out = capsys.readouterr()
        assert code == 0, (
            "target " + target + " exited " + repr(code)
            + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err
        )
        assert os.path.isfile(plan_path), "no plan.json for target " + target
        with open(plan_path) as f:
            plan = json.load(f)

        steps = field(plan, "steps")
        assert steps, "empty plan for target " + target

        read = sqlglot_dialect(adapter)
        for step in steps:
            sql = field(step, "sql")
            if not sql or not sql.strip():
                continue
            upper = sql.upper()
            if (
                adapter in ("synapse", "fabric")
                and "CREATE TABLE" in upper
                and "NOT ENFORCED" in upper
            ):
                continue
            try:
                parsed = sqlglot.parse(sql, read=read)
            except Exception as exc:
                pytest.fail(
                    "target " + target + " (" + read + "): statement does not parse: "
                    + repr(sql) + "\n" + str(exc)
                )
            assert parsed and all(p is not None for p in parsed), (
                "target " + target + ": statement parsed to nothing: " + repr(sql)
            )

        def create_index(entity):
            uid = "entity.shop." + entity
            for pos, step in enumerate(steps):
                if field(step, "kind") == "create_table" and field(step, "unique_id") == uid:
                    return pos
            return None

        cust = create_index("customer")
        orders = create_index("orders")
        assert cust is not None, "no create_table step for customer on " + target
        assert orders is not None, "no create_table step for orders on " + target
        assert cust < orders, (
            "customer is not created before orders on target " + target
        )