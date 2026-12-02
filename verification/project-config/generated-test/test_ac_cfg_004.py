# hotdocs-criterion: sha256:2831b6ed238d11c9c90efb81da927f754f1aca77a9dd8b42f5be2fd8f840a29c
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


def _same_dir(returned, expected):
    assert returned is not None
    return Path(os.path.realpath(str(returned))) == Path(os.path.realpath(str(expected)))


def test_ac_cfg_004_find_profiles_dir_search_order(tmp_path, monkeypatch):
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
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: cls(str(home))))

    # 1. No profiles_dir: falls through to ~/.dbt
    first = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(first, dbt_dir), first

    # 2. After creating ~/.dmt/profiles.yml: ~/.dmt wins over ~/.dbt
    dmt_dir = home / ".dmt"
    dmt_dir.mkdir()
    (dmt_dir / "profiles.yml").write_text(PROFILES_TEXT)
    second = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(second, dmt_dir), second

    # 3. Explicit profiles_dir without profiles.yml: raises, no fall-through
    with pytest.raises(project_config.ConfigError):
        project_config.find_profiles_dir(str(project_dir), profiles_dir=str(empty_dir))