# hotdocs-criterion: sha256:54a9dc0e008e471c2b51cbd96ebc426232c702b199d78386f353c47282fa1f65
"""AC-CFG-004: find_profiles_dir search order for the home directories and
the explicit profiles_dir that has no profiles.yml (covers R-CFG-004)."""

import os
from pathlib import Path

import pytest

import project_config


PROFILES_TEXT = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)


def _same_dir(actual, expected):
    return os.path.realpath(str(actual)) == os.path.realpath(str(expected))


def test_ac_cfg_004_home_dbt_then_home_dmt_then_config_error(tmp_path, monkeypatch):
    # Given: HOME pointing at a temp dir whose .dbt/ holds profiles.yml,
    # an empty project dir, and DMT_PROFILES_DIR unset.
    home = tmp_path / "home"
    dbt_dir = home / ".dbt"
    dbt_dir.mkdir(parents=True)
    (dbt_dir / "profiles.yml").write_text(PROFILES_TEXT, encoding="utf-8")

    project_dir = tmp_path / "project"
    project_dir.mkdir()

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("HOMEDRIVE", raising=False)
    monkeypatch.delenv("HOMEPATH", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    assert _same_dir(Path.home(), home), "precondition: Path.home() follows HOME"
    assert not (home / ".dmt").exists()
    assert not (project_dir / "profiles.yml").exists()

    # When called with no profiles_dir: Then it returns <HOME>/.dbt.
    first = project_config.find_profiles_dir(str(project_dir))
    assert first is not None
    assert _same_dir(first, dbt_dir)

    # When <HOME>/.dmt/profiles.yml is created: Then it returns <HOME>/.dmt.
    dmt_dir = home / ".dmt"
    dmt_dir.mkdir()
    (dmt_dir / "profiles.yml").write_text(PROFILES_TEXT, encoding="utf-8")

    second = project_config.find_profiles_dir(str(project_dir))
    assert second is not None
    assert _same_dir(second, dmt_dir)

    # When called with profiles_dir=<empty dir>: Then it raises ConfigError
    # rather than falling through to the home directories.
    with pytest.raises(project_config.ConfigError):
        project_config.find_profiles_dir(str(project_dir), profiles_dir=str(empty_dir))