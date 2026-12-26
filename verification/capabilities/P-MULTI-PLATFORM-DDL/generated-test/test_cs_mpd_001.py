# hotdocs-criterion: sha256:492355d41317af961653be75b2c3e4199f5806bb52d7b3f27a07d5066b75de33
"""CS-MPD-001: one model plans offline for every adapter type.

Given a project with entities "customer" and "orders" (orders references
customer) and a profile with one target for each of the ten adapter types,
when "dmt plan --offline --target <t>" runs for each target, then every run
exits 0, every rendered statement parses with sqlglot in that target's
dialect (except synapse and fabric CREATE TABLE statements containing
NOT ENFORCED; see R-TSQL-008), and "customer" is created before "orders".
"""

import json
import os
from pathlib import Path

import pytest

import deploy_task

sqlglot = pytest.importorskip("sqlglot")


# target name -> (adapter type, sqlglot dialect)
TARGETS = {
    "dev": ("duckdb", "duckdb"),
    "snowflake": ("snowflake", "snowflake"),
    "bigquery": ("bigquery", "bigquery"),
    "redshift": ("redshift", "redshift"),
    "databricks": ("databricks", "databricks"),
    "sqlserver": ("sqlserver", "tsql"),
    "synapse": ("synapse", "tsql"),
    "fabric": ("fabric", "tsql"),
    "postgres": ("postgres", "postgres"),
    "oracle": ("oracle", "oracle"),
}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YAML = (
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


def build_project(root):
    root = Path(root)
    (root / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    lines = [
        "shop:",
        "  target: dev",
        "  outputs:",
        "    dev:",
        "      type: duckdb",
        "      path: " + json.dumps(str(root / "dev.duckdb")),
        "      schema: main",
    ]
    for name, (adapter, _) in TARGETS.items():
        if name == "dev":
            continue
        lines.append("    " + name + ":")
        lines.append("      type: " + adapter)
        lines.append("      schema: main")
    (root / "profiles.yml").write_text("\n".join(lines) + "\n")
    (root / "models").mkdir()
    (root / "models" / "shop.yml").write_text(MODEL_YAML)
    return root


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    return build_project(tmp_path_factory.mktemp("cs_mpd_001"))


def _is_create_of(step, entity):
    kind = field(step, "kind")
    if kind != "create_table":
        return False
    uid = field(step, "unique_id") or ""
    rel = field(step, "relation_key") or ""
    return uid.split(".")[-1] == entity or rel.split(".")[-1] == entity


@pytest.mark.parametrize("target", list(TARGETS))
def test_offline_plan_parses_for_every_target(project, target, capsys):
    adapter, sg_dialect = TARGETS[target]
    plan_path = project / "target" / "plan.json"
    if plan_path.exists():
        os.remove(plan_path)

    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--target",
            target,
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    out = capsys.readouterr()
    assert code == 0, (
        "dmt plan --offline --target " + target + " exited " + repr(code)
        + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    )

    assert plan_path.is_file(), "plan.json not written for target " + target
    plan = json.loads(plan_path.read_text())
    assert field(plan, "adapter_type") == adapter
    steps = field(plan, "steps")
    assert steps, "plan for " + target + " has no steps"

    for step in steps:
        sql = field(step, "sql")
        assert isinstance(sql, str) and sql.strip(), (
            "empty statement in plan for " + target + ": " + repr(step)
        )
        if (
            adapter in ("synapse", "fabric")
            and sql.lstrip().upper().startswith("CREATE TABLE")
            and "NOT ENFORCED" in sql.upper()
        ):
            # R-TSQL-008: sqlglot cannot parse NOT ENFORCED in T-SQL.
            continue
        try:
            parsed = sqlglot.parse(sql, read=sg_dialect)
        except Exception as exc:  # sqlglot.errors.ParseError and friends
            pytest.fail(
                "statement does not parse in sqlglot dialect " + sg_dialect
                + " (target " + target + "): " + repr(sql) + "\n" + str(exc)
            )
        assert [p for p in parsed if p is not None], (
            "statement parsed to nothing for " + target + ": " + repr(sql)
        )

    customer_idx = [
        field(s, "index") for s in steps if _is_create_of(s, "customer")
    ]
    orders_idx = [
        field(s, "index") for s in steps if _is_create_of(s, "orders")
    ]
    assert customer_idx, "no create_table step for customer on " + target
    assert orders_idx, "no create_table step for orders on " + target
    assert min(customer_idx) < min(orders_idx), (
        "customer is not created before orders on " + target
    )