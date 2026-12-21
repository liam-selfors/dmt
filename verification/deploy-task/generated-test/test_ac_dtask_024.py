# hotdocs-criterion: sha256:061c2ad251aa5e7fb84544fbede712096617990c4f3cc57ebca7a7ffb863e7cd
import json
import os

import pytest

import deploy_task


pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    description: A customer who places orders.\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "        nullable: false\n"
    "  - name: orders\n"
    "    description: An order placed by a customer.\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('customer')\"\n"
)


def make_project(root):
    project = os.path.join(str(root), "shop")
    os.makedirs(os.path.join(project, "models"))
    with open(os.path.join(project, "dmt_project.yml"), "w") as f:
        f.write("name: shop\n" + "config-version: 1\n")
    db_path = os.path.join(project, "dev.duckdb")
    with open(os.path.join(project, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + json.dumps(db_path) + "\n"
            "      schema: main\n"
        )
    with open(os.path.join(project, "models", "shop.yml"), "w") as f:
        f.write(MODEL_YML)
    return project


def nonblank_lines(text):
    return [line.rstrip() for line in text.splitlines() if line.strip() != ""]


def test_ac_dtask_024_plan_and_apply_report_changes_not_statements(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(str(tmp_path))
    project = make_project(tmp_path)

    capsys.readouterr()
    plan_rc = deploy_task.main(["plan", "--project-dir", project])
    plan_out = capsys.readouterr()
    assert plan_rc == 0, plan_out.out + plan_out.err
    plan_lines = [line.strip() for line in plan_out.out.splitlines()]
    for expected in (
        "-- 3 additive, 0 safe, 0 destructive",
        "-- [1] additive: create schema main",
        "-- [2-3] additive: create table main.customer",
        "-- [4-5] additive: create table main.orders",
        "Plan: 3 to add, 0 safe, 0 destructive",
    ):
        assert expected in plan_lines, (expected, plan_out.out)

    apply_rc = deploy_task.main(["apply", "--project-dir", project])
    apply_out = capsys.readouterr()
    assert apply_rc == 0, apply_out.out + apply_out.err

    lines = nonblank_lines(apply_out.out)
    assert "Apply complete: 3 change(s)" in lines, apply_out.out
    idx = lines.index("Apply complete: 3 change(s)")
    assert lines[: idx + 1] == [
        "[1] success create schema main",
        "[2-3] success create table main.customer",
        "[4-5] success create table main.orders",
        "Apply complete: 3 change(s)",
    ], apply_out.out

    matching = [line for line in apply_out.out.splitlines() if "create table main.customer" in line]
    assert len(matching) == 1, apply_out.out

    rr_path = os.path.join(project, "target", "run_results.json")
    with open(rr_path) as f:
        rr = json.load(f)
    results = rr["results"]
    assert len(results) == 5
    assert [field(r, "index") for r in results] == [1, 2, 3, 4, 5]