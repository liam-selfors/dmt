# hotdocs-criterion: sha256:0224ca8c072fb50748d7a4f8e01baf61d3333bbcb8770c74b51f1c337176c3b1
import os

import pytest

import deploy_task


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (project / "models").mkdir()
    db_path = str(tmp_path / "shop_dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    return str(project)


@pytest.fixture
def project_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    d = _make_project(tmp_path)
    monkeypatch.chdir(d)
    return d


def test_plan_offline_space_form_returns_0(project_dir):
    rc = deploy_task.main(["plan", "--project-dir", project_dir, "--offline"])
    assert rc == 0


def test_plan_offline_equals_form_returns_0(project_dir):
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
    cases = [
        (["plan", "--project-dir", project_dir, "--offline"], 0),
        (["plan", "--project-dir=" + project_dir, "--offline"], 0),
        (["plan", "--target"], 3),
        (["plan", "--nope"], 3),
        (["launch"], 3),
        (["test", "--project-dir", project_dir, "--sample-size", "0"], 3),
    ]
    for argv, expected in cases:
        rc = deploy_task.main(list(argv))
        assert rc == expected, (argv, rc)