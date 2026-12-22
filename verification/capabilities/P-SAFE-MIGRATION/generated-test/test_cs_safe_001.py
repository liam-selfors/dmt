# hotdocs-criterion: sha256:05393aa4449fbda8b213d7d724b49439c8a995963dd858d8f1b47c7410ca5434
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_project(root):
    db_path = str((root / "dev.duckdb").resolve())
    write(root / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    write(
        root / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    write(
        root / "models" / "shop.yml",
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
        "        references: \"ref('customer')\"\n"
        "      - name: amount\n"
        "        type: \"decimal(12,2)\"\n",
    )
    return db_path


def run(verb_args, project_dir, capsys):
    argv = list(verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def test_cs_safe_001_apply_then_plan_is_empty(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project = tmp_path / "proj"
    project.mkdir()
    db_path = make_project(project)
    assert not os.path.exists(db_path)

    apply_code, apply_out = run(["apply"], project, capsys)
    assert apply_code == 0, apply_out

    plan_json = project / "target" / "plan.json"
    if plan_json.exists():
        plan_json.unlink()

    plan_code, plan_out = run(["plan"], project, capsys)
    assert plan_code == 0, plan_out

    assert plan_json.is_file(), plan_out
    plan = json.loads(plan_json.read_text(encoding="utf-8"))
    steps = field(plan, "steps")
    assert steps == [], "second plan has steps: " + repr(steps) + "\n" + plan_out

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT lower(table_name) FROM information_schema.tables "
            "WHERE lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    names = {r[0] for r in rows}
    assert "customer" in names, names
    assert "orders" in names, names