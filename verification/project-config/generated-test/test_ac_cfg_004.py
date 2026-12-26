# hotdocs-criterion: sha256:5ac5926c516fbd6ce182fb5275d0ecccbb7da56a12c8912351da3dbaf29ee0ed
import os
from pathlib import Path

import pytest

import project_config


def _same_dir(result, expected):
    assert result is not None
    return Path(str(result)).resolve() == Path(expected).resolve()


def test_ac_cfg_004_find_profiles_dir_search_order(tmp_path, monkeypatch):
    home = tmp_path / "home"
    dbt_dir = home / ".dbt"
    dbt_dir.mkdir(parents=True)
    (dbt_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n"
    )

    project_dir = tmp_path / "project"
    project_dir.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    # 1. No profiles_dir: only ~/.dbt holds profiles.yml.
    first = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(first, dbt_dir), first

    # 2. After creating ~/.dmt/profiles.yml, ~/.dmt wins over ~/.dbt.
    dmt_dir = home / ".dmt"
    dmt_dir.mkdir()
    (dmt_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n"
    )
    second = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(second, dmt_dir), second

    # 3. An explicit profiles_dir without profiles.yml raises, no fall-through.
    assert not (project_dir / "profiles.yml").exists()
    with pytest.raises(project_config.ConfigError):
        project_config.find_profiles_dir(
            str(project_dir), profiles_dir=str(project_dir)
        )