# hotdocs-criterion: sha256:80734071e7acf4f98a4742acff06b6b900d7bc1f6dc6d63bd5271efd4435fbb9
import os
from pathlib import Path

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
    assert Path(loaded_dir).resolve() == project_dir.resolve()

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(empty_dir))

    err = excinfo.value
    message = field(err, "message")
    assert isinstance(message, str)
    assert message.startswith("no dmt_project.yml found in")