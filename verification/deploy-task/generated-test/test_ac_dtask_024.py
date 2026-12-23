# hotdocs-criterion: sha256:3b1b511aef18a947b034b58bfefa496b7fbbc4fc8b4e105dcfb59ac70f096f6c
"""AC-DTASK-024: the README quick start plans and applies as three changes.

Covers R-DTASK-005: apply prints one line per change (group of steps), with
the same labels dmt plan shows, and run_results.json keeps one result per
statement.
"""

import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _build_project(root):
    project_dir = os.path.join(str(root), "shop")
    os.makedirs(project_dir)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    description: " + json.dumps("A customer who places orders.") + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string\n"
        "        nullable: false\n"
        "  - name: orders\n"
        "    description: " + json.dumps("An order placed by a customer.") + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: " + json.dumps("ref('customer')") + "\n",
    )
    return project_dir


def _lines(text):
    return [line.rstrip() for line in text.splitlines() if line.strip()]


def test_ac_dtask_024_quick_start_plan_and_apply_report_changes(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)
    project_dir = _build_project(tmp_path)

    capsys.readouterr()
    deploy_task.main(["plan", "--project-dir", project_dir])
    plan_out = capsys.readouterr().out
    plan_lines = _lines(plan_out)

    for expected in [
        "-- 3 additive, 0 safe, 0 destructive",
        "-- [1] additive: create schema main",
        "-- [2-3] additive: create table main.customer",
        "-- [4-5] additive: create table main.orders",
        "Plan: 3 to add, 0 safe, 0 destructive",
    ]:
        assert expected in plan_lines, (expected, plan_out)

    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    captured = capsys.readouterr()
    apply_out = captured.out
    assert rc == 0, (apply_out, captured.err)

    apply_lines = _lines(apply_out)
    expected_apply = [
        "[1] success create schema main",
        "[2-3] success create table main.customer",
        "[4-5] success create table main.orders",
        "Apply complete: 3 change(s)",
    ]
    assert apply_lines[:4] == expected_apply, apply_out

    matching = [line for line in apply_out.splitlines() if "create table main.customer" in line]
    assert len(matching) == 1, apply_out

    run_results_path = os.path.join(project_dir, "target", "run_results.json")
    with open(run_results_path, encoding="utf-8") as handle:
        run_results = json.load(handle)
    results = field(run_results, "results")
    assert len(results) == 5, results
    assert [field(r, "index") for r in results] == [1, 2, 3, 4, 5]