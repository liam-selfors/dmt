import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_load_project_defaults_and_missing_file(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text('name: shop\nconfig-version: 1\n')

    empty = tmp_path / "empty"
    empty.mkdir()

    # Pass a relative path to check project_dir comes back absolute.
    monkeypatch.chdir(tmp_path)
    cfg = project_config.load_project("proj")

    assert field(cfg, "profile") == "shop"
    assert list(field(cfg, "model_paths")) == ["models"]
    assert field(cfg, "target_path") == "target"
    defaults = field(cfg, "defaults")
    assert field(defaults, "enforcement") == "auto"
    assert field(defaults, "strict_constraints") is False
    project_dir = field(cfg, "project_dir")
    assert os.path.isabs(project_dir)
    assert os.path.realpath(project_dir) == os.path.realpath(str(proj))

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(empty))
    err = excinfo.value
    message = getattr(err, "message", None)
    if message is None:
        message = str(err)
    assert message.startswith("no dmt_project.yml found in")