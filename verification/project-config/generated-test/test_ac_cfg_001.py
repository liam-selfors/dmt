# hotdocs-criterion: sha256:dc3c25097dd712b14526b57b674c6d1b35728ba3c2d8a02a1d1a02d04ee6aa47
"""AC-CFG-001: load_project applies defaults to a minimal project and
raises ConfigError for a directory without dmt_project.yml."""

import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_minimal_project(directory):
    path = os.path.join(str(directory), "dmt_project.yml")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("name: shop\n" + "config-version: 1\n")
    return path


def test_minimal_project_gets_every_default(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write_minimal_project(project_dir)

    config = project_config.load_project(str(project_dir))

    assert field(config, "profile") == "shop"
    assert list(field(config, "model_paths")) == ["models"]
    assert list(field(config, "fixture_paths")) == ["fixtures"]
    assert field(config, "target_path") == "target"

    defaults = field(config, "defaults")
    assert field(defaults, "enforcement") == "auto"
    assert field(defaults, "strict_constraints") is False
    assert field(defaults, "constraint_validation") == "immediate"

    loaded_dir = field(config, "project_dir")
    assert isinstance(loaded_dir, str)
    assert os.path.isabs(loaded_dir)
    assert os.path.realpath(loaded_dir) == os.path.realpath(str(project_dir))


def test_empty_directory_raises_config_error(tmp_path):
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(empty_dir))

    err = excinfo.value
    message = field(err, "message")
    assert isinstance(message, str)
    assert message.startswith("no dmt_project.yml found in")


def test_both_calls_in_one_scenario(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write_minimal_project(project_dir)
    empty_dir = tmp_path / "nothing_here"
    empty_dir.mkdir()

    config = project_config.load_project(str(project_dir))
    assert field(config, "profile") == "shop"
    assert os.path.isabs(field(config, "project_dir"))

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(empty_dir))
    assert field(excinfo.value, "message").startswith("no dmt_project.yml found in")