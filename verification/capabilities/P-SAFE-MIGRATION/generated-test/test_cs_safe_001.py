# hotdocs-criterion: sha256:71826cbe664c24d3ec11ec095960ca9ad67cabe299cd68eea0e805ae7f914f26
import json
import os

import catalog_introspector
import conformance_task
import connectors
import dependency_graph
import deploy_executor
import deploy_task
import dialect_bigquery
import dialect_databricks
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_snowflake
import dialect_tsql
import diff_engine
import migration_planner
import type_system

import duckdb


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL = (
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
    "      - name: name\n"
    "        type: string\n"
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


def make_project(project_dir):
    project_dir = os.path.abspath(str(project_dir))
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + json.dumps(db_path) + "\n"
            "      schema: main\n"
        )
    os.makedirs(os.path.join(project_dir, "models"))
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as f:
        f.write(MODEL)
    # An empty database file.
    con = duckdb.connect(database=db_path)
    con.close()
    return project_dir, db_path


def run(verb, project_dir, *args):
    argv = [verb] + list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    return deploy_task.main(argv)


def table_names(db_path):
    con = duckdb.connect(database=db_path)
    try:
        rows = con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchall()
    finally:
        con.close()
    return {r[0].lower() for r in rows}


def test_cs_safe_001_apply_creates_tables_and_second_plan_is_empty(tmp_path, capsys):
    project_dir, db_path = make_project(tmp_path)

    assert "customer" not in table_names(db_path)
    assert "orders" not in table_names(db_path)

    code = run("apply", project_dir)
    out = capsys.readouterr()
    assert code == 0, out.out + out.err

    names = table_names(db_path)
    assert "customer" in names
    assert "orders" in names

    plan_path = os.path.join(project_dir, "target", "plan.json")
    if os.path.exists(plan_path):
        os.remove(plan_path)

    code = run("plan", project_dir)
    out = capsys.readouterr()
    assert code == 0, out.out + out.err

    assert os.path.isfile(plan_path), "plan did not write target/plan.json"
    with open(plan_path) as f:
        plan = json.load(f)
    steps = field(plan, "steps")
    assert list(steps) == [], "second plan has steps: " + repr(steps)