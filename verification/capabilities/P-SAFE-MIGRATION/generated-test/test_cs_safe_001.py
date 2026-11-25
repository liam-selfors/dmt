# hotdocs-criterion: sha256:d325d9b673ce37e18eedc3aa1ee0c84f6e9741a13609d3b643591b32386014ff
import json
import os

import pytest

import deploy_task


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


def _write_project(project_dir):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as fh:
        fh.write(MODEL)
    return db_path


def _run(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


def test_cs_safe_001_apply_then_plan_is_idempotent(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path.resolve())
    db_path = _write_project(project_dir)

    rc = _run("apply", project_dir)
    out = capsys.readouterr()
    assert rc == 0, "apply failed: " + out.out + out.err

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main'"
        ).fetchall()
    finally:
        con.close()
    names = {r[0].lower() for r in rows}
    assert "customer" in names, names
    assert "orders" in names, names

    plan_path = os.path.join(project_dir, "target", "plan.json")
    if os.path.exists(plan_path):
        os.remove(plan_path)

    rc2 = _run("plan", project_dir)
    out2 = capsys.readouterr()
    assert rc2 == 0, "plan failed: " + out2.out + out2.err

    assert os.path.isfile(plan_path), "plan did not write target/plan.json"
    with open(plan_path) as fh:
        plan = json.load(fh)
    steps = field(plan, "steps")
    assert steps == [], "second plan has steps: " + json.dumps(steps)