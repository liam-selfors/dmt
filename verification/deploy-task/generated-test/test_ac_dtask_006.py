# hotdocs-criterion: sha256:0df1987f9da873c95e0685e700f4926420d11117aad5eabc766b68ab7b42a6fa
import os

import pytest

import deploy_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


MODEL_V1 = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: name\n"
    "        type: string(100)\n"
)

MODEL_V2 = MODEL_V1 + (
    "      - name: email\n"
    "        type: string(200)\n"
)


def _make_project(root):
    project = os.path.join(root, "proj")
    os.makedirs(project)
    _write(
        os.path.join(project, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    db_path = os.path.join(project, "dev.duckdb")
    _write(
        os.path.join(project, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    _write(os.path.join(project, "models", "customer.yml"), MODEL_V1)
    return project


def test_ac_dtask_006_stale_saved_plan_is_refused(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project = _make_project(str(tmp_path))
    monkeypatch.chdir(project)
    common = ["--project-dir", project, "--profiles-dir", project]

    # Given that applied project
    rc = deploy_task.main(["apply"] + common)
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err

    # a plan saved by main(["plan", ...])
    rc = deploy_task.main(["plan"] + common)
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err
    assert os.path.isfile(os.path.join(project, "target", "plan.json"))

    # and then a new column added to the model
    _write(os.path.join(project, "models", "customer.yml"), MODEL_V2)

    # When apply --plan target/plan.json runs
    rc = deploy_task.main(
        ["apply", "--project-dir", project, "--profiles-dir", project,
         "--plan", "target/plan.json"]
    )
    captured = capsys.readouterr()

    # Then it returns 2 and prints the stale-plan message
    assert rc == 2, captured.out + captured.err
    assert "plan is stale: re-run dmt plan" in (captured.out + captured.err)