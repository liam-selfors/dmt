# hotdocs-criterion: sha256:bfc4487c190c1e86a68eb40417838498653f0700209192c2791f24ee191ccc84
import json
from pathlib import Path

import pytest

import deploy_task


PROJECT_YML = "name: shop\n" + "config-version: 1\n"

MODEL_BEFORE = (
    "version: 1\n"
    + "entities:\n"
    + "  - name: customer\n"
    + "    columns:\n"
    + "      - name: customer_id\n"
    + "        type: integer\n"
    + "        primary_key: true\n"
    + "      - name: name\n"
    + "        type: string\n"
)

MODEL_AFTER = MODEL_BEFORE + "      - name: email\n" + "        type: string\n"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_project(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text(PROJECT_YML)
    db_path = str(root / "dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    (root / "profiles.yml").write_text(profiles)
    models = root / "models"
    models.mkdir(exist_ok=True)
    (models / "customer.yml").write_text(MODEL_BEFORE)


def common(project_dir):
    return ["--project-dir", project_dir, "--profiles-dir", project_dir]


def test_apply_of_stale_saved_plan_is_refused(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    root = tmp_path / "proj"
    write_project(root)
    project_dir = str(root)
    monkeypatch.chdir(project_dir)

    # Given: an applied project
    rc = deploy_task.main(["apply"] + common(project_dir))
    assert rc == 0
    run_results_path = root / "target" / "run_results.json"
    assert run_results_path.is_file()

    # a plan saved by dmt plan
    rc = deploy_task.main(["plan"] + common(project_dir))
    assert rc == 0
    assert (root / "target" / "plan.json").is_file()

    # and then a new column added to the model
    (root / "models" / "customer.yml").write_text(MODEL_AFTER)

    capsys.readouterr()

    # When
    rc = deploy_task.main(
        ["apply"] + common(project_dir) + ["--plan", "target/plan.json"]
    )
    captured = capsys.readouterr()

    # Then
    assert rc == 2
    assert "plan is stale: re-run dmt plan" in (captured.out + captured.err)

    data = json.loads(run_results_path.read_text())
    assert field(data, "command") == "apply"
    assert field(data, "status") == "refused"
    assert not field(data, "results")
    assert list(field(data, "results")) == []