# hotdocs-criterion: sha256:e3a2834e8b84bbcbdd7aa2d3ba2deed2d51fdf71dcc407fc3f06ea59284297b0
"""AC-CFG-004: find_profiles_dir search order and explicit profiles_dir failure.

Given HOME pointing at a temp dir whose .dbt/ holds profiles.yml, an empty
project dir, and DMT_PROFILES_DIR unset
When find_profiles_dir is called with no profiles_dir, then after creating
<HOME>/.dmt/profiles.yml, then with profiles_dir=<empty dir>
Then it returns <HOME>/.dbt, then <HOME>/.dmt, then raises ConfigError
"""

import pathlib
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
    assert actual is not None
    return Path(actual).resolve() == Path(expected).resolve()


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    dbt_dir = home / ".dbt"
    dbt_dir.mkdir()
    (dbt_dir / "profiles.yml").write_text(PROFILES_TEXT)

    project_dir = tmp_path / "project"
    project_dir.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.setattr(
        pathlib.Path, "home", classmethod(lambda cls: cls(str(home)))
    )
    return home, project_dir


def test_ac_cfg_004_find_profiles_dir_order_and_explicit_failure(env):
    home, project_dir = env

    # 1. No profiles_dir, no env var, empty project, no ~/.dmt: falls to ~/.dbt
    first = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(first, home / ".dbt"), first

    # 2. After creating ~/.dmt/profiles.yml, ~/.dmt wins over ~/.dbt
    dmt_dir = home / ".dmt"
    dmt_dir.mkdir()
    (dmt_dir / "profiles.yml").write_text(PROFILES_TEXT)

    second = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(second, home / ".dmt"), second

    # 3. Explicit profiles_dir without profiles.yml raises, no fall-through
    assert not (project_dir / "profiles.yml").exists()
    with pytest.raises(project_config.ConfigError):
        project_config.find_profiles_dir(
            str(project_dir), profiles_dir=str(project_dir)
        )