# hotdocs-criterion: sha256:8e6580461bbad14b20a1989fee66e34d75464f846cb2db1925955a69c6e1f771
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
    assert list(field(cfg, "fixture_paths")) == ["fixtures"]
    assert field(cfg, "target_path") == "target"

    defaults = field(cfg, "defaults")
    assert field(defaults, "enforcement") == "auto"
    assert field(defaults, "strict_constraints") is False

    got_dir = field(cfg, "project_dir")
    assert os.path.isabs(got_dir)
    assert os.path.realpath(got_dir) == os.path.realpath(str(project_dir))

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(empty_dir))

    err = excinfo.value
    message = getattr(err, "message", None)
    if message is None:
        message = str(err)
    assert message.startswith("no dmt_project.yml found in"), message