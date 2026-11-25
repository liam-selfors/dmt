# hotdocs-criterion: sha256:be486ec6b3af228cb304882c22eb364353b10fabc8fd88626abf09b492f92f3b
import json
import os

import pytest

import deploy_task


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "models").mkdir()
    db_path = str(tmp_path / "warehouse.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles)
    return project


@pytest.fixture
def project_dir(tmp_path, monkeypatch):
    project = _make_project(tmp_path)
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project))
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(str(work))
    return str(project)


def test_plan_space_form_returns_0(project_dir):
    rc = deploy_task.main(["plan", "--project-dir", project_dir, "--offline"])
    assert rc == 0


def test_plan_equals_form_returns_0(project_dir):
    rc = deploy_task.main(["plan", "--project-dir=" + project_dir, "--offline"])
    assert rc == 0


def test_value_flag_without_value_returns_3(project_dir):
    rc = deploy_task.main(["plan", "--target"])
    assert rc == 3


def test_unknown_flag_returns_3(project_dir):
    rc = deploy_task.main(["plan", "--nope"])
    assert rc == 3


def test_unknown_verb_returns_3(project_dir):
    rc = deploy_task.main(["launch"])
    assert rc == 3


def test_sample_size_zero_returns_3(project_dir):
    rc = deploy_task.main(
        ["test", "--project-dir", project_dir, "--sample-size", "0"]
    )
    assert rc == 3


def test_all_cases_in_sequence(project_dir):
    results = [
        deploy_task.main(["plan", "--project-dir", project_dir, "--offline"]),
        deploy_task.main(["plan", "--project-dir=" + project_dir, "--offline"]),
        deploy_task.main(["plan", "--target"]),
        deploy_task.main(["plan", "--nope"]),
        deploy_task.main(["launch"]),
        deploy_task.main(
            ["test", "--project-dir", project_dir, "--sample-size", "0"]
        ),
    ]
    assert results == [0, 0, 3, 3, 3, 3]