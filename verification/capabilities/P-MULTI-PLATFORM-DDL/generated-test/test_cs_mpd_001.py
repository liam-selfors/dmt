# hotdocs-criterion: sha256:1c9b6254188b92d7027deb68107e3e1e8b252e6481bc6b4fe3f54f58b0276e3e
import json
import os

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


def make_project(root):
    root = str(root)
    with open(os.path.join(root, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    lines = [
        "shop:\n",
        "  target: duckdb\n",
        "  outputs:\n",
    ]
    for adapter in ADAPTERS:
        if adapter == "duckdb":
            db_path = os.path.join(root, "dev.duckdb")
            lines.append(
                "    duckdb: {type: duckdb, path: "
                + json.dumps(db_path)
                + ", schema: main}\n"
            )
        else:
            lines.append(
                "    " + adapter + ": {type: " + adapter + ", schema: main}\n"
            )
    with open(os.path.join(root, "profiles.yml"), "w") as f:
        f.write("".join(lines))
    os.makedirs(os.path.join(root, "models"), exist_ok=True)
    with open(os.path.join(root, "models", "shop.yml"), "w") as f:
        f.write(MODEL_YML)
    return root


@pytest.mark.parametrize("target", ADAPTERS)
def test_cs_mpd_001_offline_plan_per_target(tmp_path, capsys, target):
    project = make_project(tmp_path)
    plan_json = os.path.join(project, "target", "plan.json")
    if os.path.exists(plan_json):
        os.remove(plan_json)

    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--target",
            target,
            "--project-dir",
            project,
            "--profiles-dir",
            project,
        ]
    )
    out = capsys.readouterr()
    assert code == 0, (
        "dmt plan --offline --target " + target + " exited " + repr(code)
        + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    )

    assert os.path.isfile(plan_json), "plan.json not written for " + target
    with open(plan_json) as f:
        plan = json.load(f)

    steps = field(plan, "steps")
    assert steps, "plan for " + target + " has no steps"

    dialect = SQLGLOT_DIALECT[target]
    for step in steps:
        sql = field(step, "sql")
        assert isinstance(sql, str) and sql.strip(), (
            "empty sql in step " + repr(step)
        )
        if (
            target in ("synapse", "fabric")
            and sql.lstrip().upper().startswith("CREATE TABLE")
            and "NOT ENFORCED" in sql.upper()
        ):
            continue
        try:
            sqlglot.parse(sql, read=dialect)
        except Exception as exc:  # sqlglot.errors.ParseError and friends
            pytest.fail(
                "statement does not parse in sqlglot dialect " + dialect
                + " for target " + target + ":\n" + sql + "\n" + repr(exc)
            )

    customer_idx = None
    orders_idx = None
    for pos, step in enumerate(steps):
        if field(step, "kind") != "create_table":
            continue
        uid = field(step, "unique_id")
        if uid == "entity.shop.customer" and customer_idx is None:
            customer_idx = pos
        elif uid == "entity.shop.orders" and orders_idx is None:
            orders_idx = pos

    assert customer_idx is not None, "no create_table step for customer on " + target
    assert orders_idx is not None, "no create_table step for orders on " + target
    assert customer_idx < orders_idx, (
        "customer is not created before orders on " + target
    )