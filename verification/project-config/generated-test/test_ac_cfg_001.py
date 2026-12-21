# hotdocs-criterion: sha256:03be37b82401d0dbf8195a82ddc10cffbb2184b9596eed0498e79ad1d3ba77a9
"""AC-CFG-001: load_project applies defaults; a missing dmt_project.yml raises ConfigError.

Covers: R-CFG-001
"""
import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def minimal_project(tmp_path):
    project_dir = tmp_path / "shop_project"
    project_dir.mkdir()
    text = "name: shop\n" + "config-version: 1\n"
    (project_dir / "dmt_project.yml").write_text(text, encoding="utf-8")
    return project_dir


@pytest.fixture
def empty_dir(tmp_path):
    directory = tmp_path / "empty_project"
    directory.mkdir()
    return directory


def test_minimal_project_gets_defaults(minimal_project):
    config = project_config.load_project(str(minimal_project))

    assert field(config, "profile") == "shop"
    assert list(field(config, "model_paths")) == ["models"]
    assert list(field(config, "fixture_paths")) == ["fixtures"]
    assert field(config, "target_path") == "target"

    defaults = field(config, "defaults")
    assert field(defaults, "enforcement") == "auto"
    assert field(defaults, "strict_constraints") is False


def test_minimal_project_dir_is_absolute(minimal_project):
    config = project_config.load_project(str(minimal_project))

    project_dir = field(config, "project_dir")
    assert os.path.isabs(project_dir)
    assert os.path.realpath(project_dir) == os.path.realpath(str(minimal_project))


def test_relative_project_dir_is_made_absolute(minimal_project, monkeypatch):
    monkeypatch.chdir(minimal_project.parent)

    config = project_config.load_project(minimal_project.name)

    project_dir = field(config, "project_dir")
    assert os.path.isabs(project_dir)
    assert os.path.realpath(project_dir) == os.path.realpath(str(minimal_project))


def test_empty_directory_raises_config_error(empty_dir):
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(empty_dir))

    message = excinfo.value.message
    assert message.startswith("no dmt_project.yml found in")