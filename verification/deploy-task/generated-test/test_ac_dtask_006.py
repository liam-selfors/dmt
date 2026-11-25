# hotdocs-criterion: sha256:b3bc4d2de71f146ef6f77410829d16604995521f5b61117c7c3e6d813faf1130
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_V1 = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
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


def _build_project(tmp_path):
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir, exist_ok=True)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + repr(db_path) + "\n",
    )
    _write(os.path.join(project_dir, "models", "customer.yml"), MODEL_V1)
    return project_dir


def test_apply_with_stale_plan_is_refused(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    project_dir = _build_project(tmp_path)
    monkeypatch.chdir(project_dir)

    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    # Given an applied project
    rc = deploy_task.main(["apply"] + common)
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    # and a plan saved by `dmt plan`
    rc = deploy_task.main(["plan"] + common)
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert os.path.isfile(os.path.join(project_dir, "target", "plan.json"))

    # and then a new column added to the model
    _write(os.path.join(project_dir, "models", "customer.yml"), MODEL_V2)

    # When apply runs with the saved plan
    rc = deploy_task.main(
        ["apply"] + common + ["--plan", "target/plan.json"]
    )
    out = capsys.readouterr()

    # Then it returns 2 and prints the stale-plan message
    assert rc == 2, out.out + out.err
    assert "plan is stale: re-run dmt plan" in (out.err + out.out)