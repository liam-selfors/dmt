# hotdocs-criterion: sha256:dbb796d3cdf94d1de34daaf72eeae84ba30ec2bf7182204e4c298ffb35e2e8cf
"""AC-DTASK-006: `dmt apply --plan FILE` refuses a stale saved plan.

Given an applied project, a plan saved by main(["plan", ...]), and then a
new column added to the model, main(["apply", "--project-dir", dir,
"--plan", "target/plan.json"]) returns 2 and prints
"plan is stale: re-run dmt plan".
"""

import os

import pytest

import deploy_task

pytest.importorskip("duckdb")


PROJECT_YML = (
    "name: shop\n"
    "config-version: 1\n"
    "profile: shop\n"
)

MODEL_V1 = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: full_name\n"
    "        type: string\n"
)

MODEL_V2 = MODEL_V1 + (
    "      - name: email\n"
    "        type: string\n"
)


def _profiles_yml(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_apply_refuses_stale_saved_plan(tmp_path, capsys, monkeypatch):
    project_dir = str((tmp_path / "project").resolve())
    os.makedirs(project_dir, exist_ok=True)
    db_path = os.path.join(project_dir, "dev.duckdb")

    _write(os.path.join(project_dir, "dmt_project.yml"), PROJECT_YML)
    _write(os.path.join(project_dir, "profiles.yml"), _profiles_yml(db_path))
    model_path = os.path.join(project_dir, "models", "customer.yml")
    _write(model_path, MODEL_V1)

    monkeypatch.chdir(project_dir)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    # Given that applied project
    rc = deploy_task.main(["apply"] + common)
    out = capsys.readouterr()
    assert rc == 0, "initial apply failed: " + out.out + out.err

    # a plan saved by main(["plan", ...])
    rc = deploy_task.main(["plan"] + common)
    out = capsys.readouterr()
    assert rc in (0, 2), "plan failed: " + out.out + out.err
    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path), "plan did not write target/plan.json"

    # and then a new column added to the model
    _write(model_path, MODEL_V2)

    # When apply runs with the saved plan
    rc = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir,
         "--plan", "target/plan.json"]
    )
    out = capsys.readouterr()
    combined = out.out + out.err

    # Then it returns 2 and prints the staleness message
    assert rc == 2, "expected refusal (2), got " + repr(rc) + ": " + combined
    assert "plan is stale: re-run dmt plan" in combined, combined