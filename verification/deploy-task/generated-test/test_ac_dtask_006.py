# hotdocs-criterion: sha256:eb119ed34af514cce0319e1910e40db8f32e880e783c15215195ff9a05a4408c
import os

import pytest

import deploy_task


pytest.importorskip("duckdb")


MODEL_BEFORE = (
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

MODEL_AFTER = MODEL_BEFORE + (
    "      - name: email\n"
    "        type: string\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(project_dir):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(os.path.join(project_dir, "models", "customer.yml"), MODEL_BEFORE)


def test_ac_dtask_006_stale_saved_plan_is_refused(tmp_path, monkeypatch, capsys):
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    _make_project(project_dir)
    monkeypatch.chdir(project_dir)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    # Given: an applied project
    rc = deploy_task.main(["apply"] + common)
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    # and a plan saved by `dmt plan`
    rc = deploy_task.main(["plan"] + common)
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert os.path.isfile(os.path.join(project_dir, "target", "plan.json"))

    # and then a new column added to the model
    _write(os.path.join(project_dir, "models", "customer.yml"), MODEL_AFTER)

    # When
    rc = deploy_task.main(["apply"] + common + ["--plan", "target/plan.json"])
    out = capsys.readouterr()

    # Then
    assert rc == 2, out.out + out.err
    assert "plan is stale: re-run dmt plan" in (out.out + out.err)