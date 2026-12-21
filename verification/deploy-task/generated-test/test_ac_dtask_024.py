# hotdocs-criterion: sha256:03efcff62bb073db7431071d16e3d8bfa5da2d5ea22628bf728edd472164db5f
"""AC-DTASK-024: plan and apply of the README quick start project report
one line per change (group), while run_results.json keeps one result per
statement."""

import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(root):
    project_dir = os.path.join(str(root), "shop")
    os.makedirs(project_dir, exist_ok=True)

    # Minimal project: exactly these two lines.
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )

    db_path = os.path.join(project_dir, "dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles)

    model = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    description: " + json.dumps("A customer who places orders.") + "\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string\n"
        + "        nullable: false\n"
        + "  - name: orders\n"
        + "    description: " + json.dumps("An order placed by a customer.") + "\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "        references: " + json.dumps("ref('customer')") + "\n"
    )
    _write(os.path.join(project_dir, "models", "shop.yml"), model)
    return project_dir


def _lines(text):
    return [line.rstrip() for line in text.splitlines() if line.strip() != ""]


def test_ac_dtask_024_apply_reports_changes_and_keeps_statement_results(
    tmp_path, monkeypatch, capsys
):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project_dir = _build_project(tmp_path)

    capsys.readouterr()
    deploy_task.main(["plan", "--project-dir", project_dir])
    plan_out = capsys.readouterr().out
    plan_lines = [line.strip() for line in plan_out.splitlines()]

    assert "-- 3 additive, 0 safe, 0 destructive" in plan_lines, plan_out
    assert "-- [1] additive: create schema main" in plan_lines, plan_out
    assert "-- [2-3] additive: create table main.customer" in plan_lines, plan_out
    assert "-- [4-5] additive: create table main.orders" in plan_lines, plan_out
    assert "Plan: 3 to add, 0 safe, 0 destructive" in plan_lines, plan_out

    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    captured = capsys.readouterr()
    apply_out = captured.out
    assert rc == 0, apply_out + "\n" + captured.err

    lines = _lines(apply_out)
    expected = [
        "[1] success create schema main",
        "[2-3] success create table main.customer",
        "[4-5] success create table main.orders",
        "Apply complete: 3 change(s)",
    ]
    assert "Apply complete: 3 change(s)" in lines, apply_out
    end = lines.index("Apply complete: 3 change(s)")
    assert lines[: end + 1] == expected, apply_out

    matching = [line for line in apply_out.splitlines()
                if "create table main.customer" in line]
    assert len(matching) == 1, apply_out

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path, encoding="utf-8") as fh:
        run_results = json.load(fh)
    results = field(run_results, "results")
    assert len(results) == 5
    assert [field(r, "index") for r in results] == [1, 2, 3, 4, 5]