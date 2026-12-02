# hotdocs-criterion: sha256:d011e99695bd3717c68662fa551d577577613fcac255e5fe635f77e9c8c9d8b1
import os

import pytest

import deploy_task


PROJECT_YML = "name: shop\nconfig-version: 1\nprofile: shop\n"

MODEL_V1 = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    schema: main\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_name\n"
    "        type: string(100)\n"
)

MODEL_V2 = MODEL_V1 + (
    "      - name: email\n"
    "        type: string(200)\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _profiles(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + repr(db_path) + "\n"
    )


def test_apply_with_stale_saved_plan_is_refused(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")

    project = tmp_path / "proj"
    project.mkdir()
    proj_dir = str(project)
    db_path = str(project / "dev.duckdb")

    _write(os.path.join(proj_dir, "dmt_project.yml"), PROJECT_YML)
    _write(os.path.join(proj_dir, "profiles.yml"), _profiles(db_path))
    model_path = os.path.join(proj_dir, "models", "shop.yml")
    _write(model_path, MODEL_V1)

    # Relative "target/plan.json" resolves the same whether read against
    # the working directory or the project directory.
    monkeypatch.chdir(proj_dir)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    common = ["--project-dir", proj_dir, "--profiles-dir", proj_dir]

    # Given that applied project
    rc = deploy_task.main(["apply"] + common)
    out_err = capsys.readouterr()
    assert rc == 0, out_err.out + out_err.err

    # a plan saved by main(["plan", ...])
    rc = deploy_task.main(["plan"] + common)
    out_err = capsys.readouterr()
    assert rc == 0, out_err.out + out_err.err
    assert os.path.isfile(os.path.join(proj_dir, "target", "plan.json"))

    # and then a new column added to the model
    _write(model_path, MODEL_V2)

    # When apply runs with the saved plan
    rc = deploy_task.main(
        ["apply"] + common + ["--plan", "target/plan.json"]
    )
    captured = capsys.readouterr()

    # Then it returns 2 and prints the stale message
    assert rc == 2, captured.out + captured.err
    assert "plan is stale: re-run dmt plan" in (captured.out + captured.err)