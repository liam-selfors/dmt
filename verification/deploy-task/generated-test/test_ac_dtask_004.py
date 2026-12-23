# hotdocs-criterion: sha256:e0ea68bdf46a4261cdd91ce1c937804d90c6779bfb625d321971039ed3cc09c3
import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(root):
    project_dir = str(root / "proj")
    os.makedirs(project_dir, exist_ok=True)
    db_path = str(root / "proj" / "dev.duckdb")
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" "config-version: 1\n" "profile: shop\n",
    )
    write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: name\n"
        "        type: string(100)\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: ref('customer')\n"
        "      - name: amount\n"
        "        type: decimal(12,2)\n",
    )
    return project_dir, db_path


def test_apply_then_plan_reports_no_changes(tmp_path, capsys):
    project_dir, db_path = make_project(tmp_path)

    rc = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    captured = capsys.readouterr()
    apply_out = captured.out + captured.err
    assert rc == 0, apply_out
    assert "Apply complete" in apply_out

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path, encoding="utf-8") as fh:
        rr = json.load(fh)
    assert rr["command"] == "apply"
    assert rr["status"] == "success"

    import duckdb

    con = duckdb.connect(db_path)
    try:
        rows = con.execute(
            "SELECT lower(table_name) FROM information_schema.tables "
            "WHERE lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    names = {r[0] for r in rows}
    assert "customer" in names
    assert "orders" in names

    rc2 = deploy_task.main(
        ["plan", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    captured2 = capsys.readouterr()
    plan_out = captured2.out + captured2.err
    assert rc2 == 0, plan_out
    assert "No changes." in plan_out