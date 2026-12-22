# hotdocs-criterion: sha256:b37d3f3a0e52569f603cac7c11b1a98bc6959751b30e8ecca1a09f7070ace4cb
import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cfg_001_minimal_project_defaults_and_missing_file(tmp_path):
    project_dir = tmp_path / "shop_project"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )

    project = project_config.load_project(str(project_dir))

    assert field(project, "profile") == "shop"
    assert list(field(project, "model_paths")) == ["models"]
    assert list(field(project, "fixture_paths")) == ["fixtures"]
    assert field(project, "target_path") == "target"

    defaults = field(project, "defaults")
    assert field(defaults, "enforcement") == "auto"
    assert field(defaults, "strict_constraints") is False
    assert field(defaults, "constraint_validation") == "immediate"

    loaded_dir = field(project, "project_dir")
    assert isinstance(loaded_dir, str)
    assert os.path.isabs(loaded_dir)
    assert os.path.samefile(loaded_dir, str(project_dir))

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(empty_dir))

    err = excinfo.value
    message = getattr(err, "message")
    assert isinstance(message, str)
    assert message.startswith("no dmt_project.yml found in")