# hotdocs-criterion: sha256:8557eaa4e06173f1f4470d2b4eac3740b5ae855fa57a6aeace69ed57c3bd8529
import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cfg_001_minimal_project_defaults_and_missing_file(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )

    cfg = project_config.load_project(str(project_dir))

    assert field(cfg, "profile") == "shop"
    assert list(field(cfg, "model_paths")) == ["models"]
    assert field(cfg, "target_path") == "target"

    defaults = field(cfg, "defaults")
    assert field(defaults, "enforcement") == "auto"
    assert field(defaults, "strict_constraints") is False

    pdir = field(cfg, "project_dir")
    assert os.path.isabs(str(pdir))
    assert os.path.realpath(str(pdir)) == os.path.realpath(str(project_dir))

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(empty_dir))

    err = excinfo.value
    message = field(err, "message")
    assert isinstance(message, str)
    assert message.startswith("no dmt_project.yml found in")