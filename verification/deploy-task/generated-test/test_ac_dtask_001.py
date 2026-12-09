# hotdocs-criterion: sha256:6dc4ce409ca87f19339508926d34c583fe501e44a71adc1a56bf41c62aba6e5f
import os

import pytest

import deploy_task


def _make_project(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (project_dir / "models").mkdir()
    db_path = str(tmp_path / "shop.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    return str(project_dir)


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    project_dir = _make_project(tmp_path)
    monkeypatch.chdir(project_dir)
    return project_dir


def test_ac_dtask_001_argument_parsing_exit_codes(project):
    d = project

    rc1 = deploy_task.main(["plan", "--project-dir", d, "--offline"])
    assert rc1 == 0

    rc2 = deploy_task.main(["plan", "--project-dir=" + d, "--offline"])
    assert rc2 == 0

    rc3 = deploy_task.main(["plan", "--target"])
    assert rc3 == 3

    rc4 = deploy_task.main(["plan", "--nope"])
    assert rc4 == 3

    rc5 = deploy_task.main(["launch"])
    assert rc5 == 3

    rc6 = deploy_task.main(["test", "--project-dir", d, "--sample-size", "0"])
    assert rc6 == 3