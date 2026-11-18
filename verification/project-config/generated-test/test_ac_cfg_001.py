# hotdocs-criterion: sha256:ac6f4f5c816d800590f9d198580d7fe78ddeb3646e93a4e3bd94fd9f6986ae87
import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cfg_001_minimal_project_defaults_and_missing_file(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n", encoding="utf-8")

    empty = tmp_path / "empty"
    empty.mkdir()

    # Pass a relative path so that "project_dir is absolute" is meaningful.
    monkeypatch.chdir(tmp_path)
    cfg = project_config.load_project("proj")

    assert field(cfg, "profile") == "shop"
    assert list(field(cfg, "model_paths")) == ["models"]
    assert field(cfg, "target_path") == "target"

    defaults = field(cfg, "defaults")
    assert field(defaults, "enforcement") == "auto"
    assert field(defaults, "strict_constraints") is False

    project_dir = field(cfg, "project_dir")
    assert isinstance(project_dir, str)
    assert os.path.isabs(project_dir)
    assert os.path.realpath(project_dir) == os.path.realpath(str(proj))

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(empty))

    err = excinfo.value
    message = getattr(err, "message")
    assert isinstance(message, str)
    assert message.startswith("no dmt_project.yml found in")