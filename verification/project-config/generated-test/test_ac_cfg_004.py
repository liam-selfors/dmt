import os
import pathlib
from pathlib import Path

import pytest

import project_config


def _same_dir(result, expected):
    assert result is not None, "find_profiles_dir returned None"
    return Path(os.path.realpath(str(result))) == Path(os.path.realpath(str(expected)))


def test_find_profiles_dir_precedence_home_dirs_and_explicit_missing(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    dbt_dir = home / ".dbt"
    dbt_dir.mkdir()
    (dbt_dir / "profiles.yml").write_text(
        "shop:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n      schema: main\n      path: dev.duckdb\n"
    )

    project_dir = tmp_path / "project"
    project_dir.mkdir()

    empty_dir = tmp_path / "empty_profiles"
    empty_dir.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(pathlib.Path, "home", classmethod(lambda cls: cls(str(home))))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    # 1) Only ~/.dbt holds profiles.yml -> returns <HOME>/.dbt
    result1 = project_config.find_profiles_dir(str(project_dir))
    assert isinstance(result1, str)
    assert _same_dir(result1, dbt_dir), f"expected {dbt_dir}, got {result1!r}"

    # 2) After creating ~/.dmt/profiles.yml -> ~/.dmt takes precedence over ~/.dbt
    dmt_dir = home / ".dmt"
    dmt_dir.mkdir()
    (dmt_dir / "profiles.yml").write_text(
        "shop:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n      schema: main\n      path: dev.duckdb\n"
    )
    result2 = project_config.find_profiles_dir(str(project_dir))
    assert isinstance(result2, str)
    assert _same_dir(result2, dmt_dir), f"expected {dmt_dir}, got {result2!r}"

    # 3) Explicit profiles_dir without profiles.yml -> ConfigError, no fall-through
    with pytest.raises(project_config.ConfigError):
        project_config.find_profiles_dir(str(project_dir), profiles_dir=str(empty_dir))