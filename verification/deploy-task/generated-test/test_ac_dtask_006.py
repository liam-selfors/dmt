# hotdocs-criterion: sha256:60627224ab16e825d0ac879afcf4490585b448dd3114954d4fe4891b7078e66d
"""AC-DTASK-006: applying a saved plan that a later model change made stale is refused.

Given an applied project, a plan saved by `dmt plan`, and then a new column
added to the model, `dmt apply --plan target/plan.json` returns 2, prints
`plan is stale: re-run dmt plan`, and writes run_results.json with command
`apply`, status `refused` and no results.
"""

import json
import os

import deploy_task


PROJECT_NAME = "shop"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _model_text(with_email):
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: integer\n"
        "        primary_key: true\n"
        "      - name: name\n"
        "        type: string\n"
    )
    if with_email:
        text = text + (
            "      - name: email\n"
            "        type: string\n"
        )
    return text


def _build_project(root):
    project_dir = os.path.join(root, "proj")
    os.makedirs(project_dir, exist_ok=True)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: " + PROJECT_NAME + "\n" + "config-version: 1\n",
    )
    db_path = os.path.join(root, "warehouse.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        PROJECT_NAME + ":\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(os.path.join(project_dir, "models", "shop.yml"), _model_text(False))
    return project_dir


def test_ac_dtask_006_stale_saved_plan_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = _build_project(str(tmp_path))
    monkeypatch.chdir(project_dir)
    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    # Given: that applied project.
    first = deploy_task.main(["apply"] + common)
    first_out = capsys.readouterr()
    assert first == 0, "initial apply failed: " + first_out.out + first_out.err

    # And a plan saved by `dmt plan`.
    planned = deploy_task.main(["plan"] + common)
    plan_out = capsys.readouterr()
    assert planned == 0, "plan failed: " + plan_out.out + plan_out.err
    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path)

    # And then a new column added to the model.
    _write(os.path.join(project_dir, "models", "shop.yml"), _model_text(True))

    run_results_path = os.path.join(project_dir, "target", "run_results.json")

    # When: apply with the saved (now stale) plan.
    code = deploy_task.main(["apply"] + common + ["--plan", "target/plan.json"])
    captured = capsys.readouterr()

    # Then: it returns 2 and prints the staleness line.
    assert code == 2, "expected 2, got " + repr(code) + ": " + captured.out + captured.err
    lines = (captured.out + "\n" + captured.err).splitlines()
    assert "plan is stale: re-run dmt plan" in [line.strip() for line in lines], (
        "staleness message missing; stdout=" + repr(captured.out) + " stderr=" + repr(captured.err)
    )

    # And run_results.json records a refused apply with no results.
    assert os.path.isfile(run_results_path)
    with open(run_results_path, encoding="utf-8") as handle:
        results = json.load(handle)
    assert field(results, "command") == "apply"
    assert field(results, "status") == "refused"
    assert field(results, "results") == []