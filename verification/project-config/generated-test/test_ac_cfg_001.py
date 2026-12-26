# hotdocs-criterion: sha256:6e5484c03beff95ff383de9265dd59d63bbb7f284b6e27eaf1c1f8e6931306b9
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

    empty_dir = tmp_path / "empty_project"
    empty_dir.mkdir()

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

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(empty_dir))

    err = excinfo.value
    message = getattr(err, "message")
    assert isinstance(message, str)
    assert message.startswith("no dmt_project.yml found in")