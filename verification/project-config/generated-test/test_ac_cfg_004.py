# hotdocs-criterion: sha256:9ba9564c0df2145f084ed305d22c792cd98395b6e02b25d2d7c450f2c65b25af
"""AC-CFG-004: find_profiles_dir search order and explicit profiles_dir failure.

Given HOME pointing at a temp dir whose .dbt/ holds profiles.yml, an empty
project dir, and DMT_PROFILES_DIR unset.
When find_profiles_dir is called with no profiles_dir, then after creating
<HOME>/.dmt/profiles.yml, then with profiles_dir=<empty dir>.
Then it returns <HOME>/.dbt, then <HOME>/.dmt, then raises ConfigError.
"""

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
    return Path(str(actual)).resolve() == Path(str(expected)).resolve()


def test_ac_cfg_004_find_profiles_dir_order_and_explicit_dir(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    dbt_dir = home / ".dbt"
    dbt_dir.mkdir()
    (dbt_dir / "profiles.yml").write_text(PROFILES_TEXT)

    project_dir = tmp_path / "project"
    project_dir.mkdir()

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    assert Path.home().resolve() == home.resolve()

    # 1. No profiles_dir: falls through project dir and ~/.dmt to ~/.dbt.
    first = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(first, dbt_dir), first

    # 2. After creating ~/.dmt/profiles.yml, ~/.dmt wins over ~/.dbt.
    dmt_dir = home / ".dmt"
    dmt_dir.mkdir()
    (dmt_dir / "profiles.yml").write_text(PROFILES_TEXT)

    second = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(second, dmt_dir), second

    # 3. Explicit profiles_dir without profiles.yml raises, no fall-through.
    with pytest.raises(project_config.ConfigError):
        project_config.find_profiles_dir(str(project_dir), profiles_dir=str(empty_dir))