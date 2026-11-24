# hotdocs-criterion: sha256:fb57360b600778a4c8b78148f6e4e946a62346369090680fc232614142e62359
import os
from pathlib import Path

import pytest

import project_config


def _same_dir(result, expected):
    assert result is not None
    return Path(os.path.realpath(str(result))) == Path(os.path.realpath(str(expected)))


def test_ac_cfg_004_find_profiles_dir_search_order(tmp_path, monkeypatch):
    home = tmp_path / "home"
    dbt_dir = home / ".dbt"
    dbt_dir.mkdir(parents=True)
    (dbt_dir / "profiles.yml").write_text(
        "shop:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n      schema: main\n"
    )

    project_dir = tmp_path / "project"
    project_dir.mkdir()

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    # First call: only ~/.dbt holds profiles.yml.
    first = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(first, dbt_dir), first

    # Second call: ~/.dmt/profiles.yml now exists and wins over ~/.dbt.
    dmt_dir = home / ".dmt"
    dmt_dir.mkdir()
    (dmt_dir / "profiles.yml").write_text(
        "shop:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n      schema: main\n"
    )
    second = project_config.find_profiles_dir(str(project_dir))
    assert _same_dir(second, dmt_dir), second

    # Third call: an explicit profiles_dir without profiles.yml raises.
    with pytest.raises(project_config.ConfigError):
        project_config.find_profiles_dir(str(project_dir), profiles_dir=str(empty_dir))