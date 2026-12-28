# hotdocs-criterion: sha256:c6e9a13ce0665486095f70f6ebb5b2c242f1166b269aab41a4ac99811cc903dc
"""AC-DTASK-037: the plan summary counts changes that existing rows can refuse.

Covers: R-DTASK-004
"""
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_NOT_NULL_ABSENT = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "        nullable: true\n"
)

MODEL_EMAIL_NOT_NULL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "        nullable: false\n"
)

MODEL_NULLABLE_WITH_DESCRIPTION = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    description: People\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "        nullable: true\n"
)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(root):
    project = os.path.join(root, "shop")
    os.makedirs(project)
    write(os.path.join(project, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    db_path = os.path.join(root, "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    write(os.path.join(project, "profiles.yml"), profiles)
    write(os.path.join(project, "models", "customer.yml"), MODEL_NOT_NULL_ABSENT)
    return project


def summary_line(out):
    lines = [line for line in out.splitlines() if line.startswith("Plan: ")]
    assert lines, "no 'Plan: ' line in stdout:\n" + out
    return lines[-1]


def read_plan_steps(project):
    with open(os.path.join(project, "target", "plan.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    return data["steps"]


def test_ac_dtask_037_refusable_steps_are_counted(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project = make_project(str(tmp_path))
    model = os.path.join(project, "models", "customer.yml")

    rc = deploy_task.main(["apply", "--project-dir", project])
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err

    # When email is made not nullable and plan runs
    write(model, MODEL_EMAIL_NOT_NULL)
    rc = deploy_task.main(["plan", "--project-dir", project])
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err
    assert summary_line(captured.out) == (
        "Plan: 0 to add, 1 safe, 0 destructive (1 can be refused by existing rows)"
    )
    steps = read_plan_steps(project)
    assert len(steps) == 1, steps
    assert steps[0]["can_be_refused"] is True
    assert steps[0]["classification"] == "safe"

    # When email is made nullable again, customer gets a description, and plan runs
    write(model, MODEL_NULLABLE_WITH_DESCRIPTION)
    rc = deploy_task.main(["plan", "--project-dir", project])
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err
    assert summary_line(captured.out) == "Plan: 0 to add, 1 safe, 0 destructive"
    steps = read_plan_steps(project)
    assert len(steps) == 1, steps
    assert steps[0]["can_be_refused"] is False