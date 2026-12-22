# hotdocs-criterion: sha256:e4596d4dfd2862f275f2aeba2f65044735fcf9f2adcb0233f2bf1a7fae497a32
import os
from pathlib import Path

import pytest

import project_config


def _same_dir(actual, expected):
    assert actual is not None
    return Path(actual).resolve() == Path(expected).resolve()


def test_ac_cfg_004_find_profiles_dir_search_order_and_explicit_dir_error(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    dbt_dir = home / ".dbt"
    dbt_dir.mkdir()
    (dbt_dir / "profiles.yml").write_text(
        "shop:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n      schema: main\n"
    )

    project_dir = tmp_path / "project"
    project_dir.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: Path(str(home))))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(tmp_path)

    # 1. No profiles_dir: falls through to ~/.dbt
    first = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(first, dbt_dir), first

    # 2. After creating ~/.dmt/profiles.yml: ~/.dmt wins over ~/.dbt
    dmt_dir = home / ".dmt"
    dmt_dir.mkdir()
    (dmt_dir / "profiles.yml").write_text(
        "shop:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n      schema: main\n"
    )
    second = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(second, dmt_dir), second

    # 3. Explicit profiles_dir without profiles.yml: raises, no fall-through
    assert not (project_dir / "profiles.yml").exists()
    with pytest.raises(project_config.ConfigError):
        project_config.find_profiles_dir(str(project_dir), profiles_dir=str(project_dir))