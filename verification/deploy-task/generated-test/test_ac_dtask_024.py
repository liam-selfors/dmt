# hotdocs-criterion: sha256:dbe99b53fcd5a37eba1d8fd8b0410b5870b949a361cf59b619df1c3f7f89373c
"""AC-DTASK-024: plan and apply on the README quick start project report one
line per change (group of statements), while run_results.json keeps one
result per statement."""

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
    project_dir = os.path.join(str(root), "shop")
    os.makedirs(project_dir)
    write(os.path.join(project_dir, "dmt_project.yml"),
          "name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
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
        "    description: \"A customer who places orders.\"\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string\n"
        "        nullable: false\n"
        "  - name: orders\n"
        "    description: \"An order placed by a customer.\"\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('customer')\"\n",
    )
    return project_dir


def lines_of(text):
    return [line.rstrip() for line in text.splitlines()]


def test_ac_dtask_024_apply_reports_one_line_per_change(tmp_path, monkeypatch, capsys):
    project_dir = make_project(tmp_path)
    monkeypatch.setenv("DMT_PROFILES_DIR", project_dir)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(str(tmp_path))

    capsys.readouterr()
    plan_rc = deploy_task.main(["plan", "--project-dir", project_dir])
    plan_out = capsys.readouterr().out
    assert plan_rc == 0, plan_out
    plan_lines = [line.strip() for line in lines_of(plan_out)]
    for expected in (
        "-- 3 additive, 0 safe, 0 destructive",
        "-- [1] additive: create schema main",
        "-- [2-3] additive: create table main.customer",
        "-- [4-5] additive: create table main.orders",
        "Plan: 3 to add, 0 safe, 0 destructive",
    ):
        assert expected in plan_lines, (expected, plan_out)

    apply_rc = deploy_task.main(["apply", "--project-dir", project_dir])
    captured = capsys.readouterr()
    apply_out = captured.out
    assert apply_rc == 0, (apply_out, captured.err)

    apply_lines = [line.strip() for line in lines_of(apply_out) if line.strip()]
    complete = "Apply complete: 3 change(s)"
    assert complete in apply_lines, apply_out
    head = apply_lines[: apply_lines.index(complete) + 1]
    assert head == [
        "[1] success create schema main",
        "[2-3] success create table main.customer",
        "[4-5] success create table main.orders",
        complete,
    ], apply_out

    matching = [l for l in lines_of(apply_out) if "create table main.customer" in l]
    assert len(matching) == 1, apply_out

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path, encoding="utf-8") as fh:
        run_results = json.load(fh)
    results = field(run_results, "results")
    assert len(results) == 5
    assert [field(r, "index") for r in results] == [1, 2, 3, 4, 5]