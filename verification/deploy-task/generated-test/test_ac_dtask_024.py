# hotdocs-criterion: sha256:e7d19966a0d85fa5e358e52d5f9620790e26463232399f91b7ffb36c55e62e12
"""AC-DTASK-024: plan and apply of the README quick-start project report one
line per change (group), not per statement, while run_results.json keeps
one result per statement."""

import json
import os

import deploy_task


MODEL_YAML = (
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
    "        references: ref('customer')\n"
)


def make_project(root):
    project = root / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YAML, encoding="utf-8")
    return project


def stripped_lines(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def test_ac_dtask_024_plan_and_apply_report_changes_not_statements(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = make_project(tmp_path)
    monkeypatch.chdir(project)
    d = str(project)

    capsys.readouterr()
    plan_rc = deploy_task.main(["plan", "--project-dir", d])
    plan_out = capsys.readouterr()
    plan_lines = stripped_lines(plan_out.out)
    assert plan_rc in (0, 2), (plan_rc, plan_out.out, plan_out.err)

    for expected in [
        "-- 3 additive, 0 safe, 0 destructive",
        "-- [1] additive: create schema main",
        "-- [2-3] additive: create table main.customer",
        "-- [4-5] additive: create table main.orders",
        "Plan: 3 to add, 0 safe, 0 destructive",
    ]:
        assert expected in plan_lines, (expected, plan_out.out, plan_out.err)

    apply_rc = deploy_task.main(["apply", "--project-dir", d])
    apply_out = capsys.readouterr()
    assert apply_rc == 0, (apply_out.out, apply_out.err)

    apply_lines = stripped_lines(apply_out.out)
    complete = "Apply complete: 3 change(s)"
    assert complete in apply_lines, (apply_out.out, apply_out.err)
    idx = apply_lines.index(complete)
    assert apply_lines[: idx + 1] == [
        "[1] success create schema main",
        "[2-3] success create table main.customer",
        "[4-5] success create table main.orders",
        complete,
    ], apply_out.out

    matching = [
        line for line in apply_out.out.splitlines()
        if "create table main.customer" in line
    ]
    assert len(matching) == 1, apply_out.out

    rr_path = os.path.join(d, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path, encoding="utf-8") as fh:
        rr = json.load(fh)
    results = rr["results"]
    assert len(results) == 5, results
    assert [r["index"] for r in results] == [1, 2, 3, 4, 5]