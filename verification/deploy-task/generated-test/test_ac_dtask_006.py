# hotdocs-criterion: sha256:a08f9cd7c2acae52fab2799deb38470339e7f1f4486198e1fa342f066b322e64
"""AC-DTASK-006: `dmt apply --plan FILE` refuses a stale saved plan.

Given an applied project, a plan saved by ``main(["plan", ...])`` and then a
new column added to the model, ``main(["apply", "--project-dir", dir,
"--plan", "target/plan.json"])`` returns 2, prints
"plan is stale: re-run dmt plan", and run_results.json has command apply,
status refused and no results.
"""

import json
import os

import pytest

import deploy_task


STALE_MESSAGE = "plan is stale: re-run dmt plan"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model_yaml(with_extra_column):
    lines = [
        "version: 1",
        "entities:",
        "  - name: customer",
        "    columns:",
        "      - name: id",
        "        type: integer",
        "        primary_key: true",
        "      - name: name",
        "        type: string(100)",
    ]
    if with_extra_column:
        lines += [
            "      - name: email",
            "        type: string(200)",
        ]
    return "\n".join(lines) + "\n"


def _build_project(project_dir):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      schema: main\n"
        + "      path: " + json.dumps(db_path) + "\n"
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles)
    _write(os.path.join(project_dir, "models", "customer.yml"), _model_yaml(False))


def _read_run_results(project_dir):
    path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(path), "run_results.json was not written"
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def test_apply_refuses_stale_saved_plan(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    _build_project(project_dir)
    # Make the relative --plan path resolve the same way whether the
    # component reads it against the cwd or the project directory.
    monkeypatch.chdir(project_dir)

    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    # Given: the project has been applied.
    rc = deploy_task.main(["apply"] + common)
    capsys.readouterr()
    assert rc == 0, "initial apply did not succeed"
    first = _read_run_results(project_dir)
    assert first["command"] == "apply"

    # And: a plan saved by dmt plan.
    rc = deploy_task.main(["plan"] + common)
    capsys.readouterr()
    assert rc == 0, "dmt plan did not succeed"
    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path), "dmt plan did not save target/plan.json"

    # And then: a new column added to the model.
    _write(os.path.join(project_dir, "models", "customer.yml"), _model_yaml(True))

    # When
    rc = deploy_task.main(
        ["apply"] + common + ["--plan", "target/plan.json"]
    )
    captured = capsys.readouterr()

    # Then
    assert rc == 2
    assert STALE_MESSAGE in captured.out + captured.err

    results = _read_run_results(project_dir)
    assert results["command"] == "apply"
    assert results["status"] == "refused"
    assert results["results"] == []