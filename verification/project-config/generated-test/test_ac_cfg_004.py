# hotdocs-criterion: sha256:95fa3fd12cb718f99d26fba35581ae67b28b416f23bbc28316fb5ff7fa106c41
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


def _same_dir(result, expected):
    assert result is not None
    return Path(str(result)).resolve() == Path(expected).resolve()


def test_ac_cfg_004_profiles_dir_search_order(tmp_path, monkeypatch):
    home = tmp_path / "home"
    dbt_dir = home / ".dbt"
    dbt_dir.mkdir(parents=True)
    (dbt_dir / "profiles.yml").write_text(PROFILES_TEXT)

    project_dir = tmp_path / "project"
    project_dir.mkdir()

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: cls(str(home))))

    # 1. Only ~/.dbt holds profiles.yml.
    first = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(first, dbt_dir), first

    # 2. After creating ~/.dmt/profiles.yml, ~/.dmt wins over ~/.dbt.
    dmt_dir = home / ".dmt"
    dmt_dir.mkdir()
    (dmt_dir / "profiles.yml").write_text(PROFILES_TEXT)
    second = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(second, dmt_dir), second

    # 3. An explicit profiles_dir without profiles.yml raises, no fall-through.
    with pytest.raises(project_config.ConfigError):
        project_config.find_profiles_dir(str(project_dir), profiles_dir=str(empty_dir))