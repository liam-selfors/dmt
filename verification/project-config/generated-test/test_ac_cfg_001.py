# hotdocs-criterion: sha256:c4325f2ef94a5dd78ef0387e6a1ac779c80fb4e408b98230d9a355c0402b9bbc
import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cfg_001_minimal_project_defaults_and_missing_file(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )

    cfg = project_config.load_project(str(project_dir))

    assert field(cfg, "profile") == "shop"
    assert list(field(cfg, "model_paths")) == ["models"]
    assert list(field(cfg, "fixture_paths")) == ["fixtures"]
    assert field(cfg, "target_path") == "target"

    defaults = field(cfg, "defaults")
    assert field(defaults, "enforcement") == "auto"
    assert field(defaults, "strict_constraints") is False
    assert field(defaults, "constraint_validation") == "immediate"

    pd = field(cfg, "project_dir")
    assert isinstance(pd, str)
    assert os.path.isabs(pd)
    assert os.path.samefile(pd, str(project_dir))

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(empty_dir))

    err = excinfo.value
    assert err.message.startswith("no dmt_project.yml found in")