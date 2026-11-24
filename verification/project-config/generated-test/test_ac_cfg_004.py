# hotdocs-criterion: sha256:acd7e24348546788299be648a685adb6595a502a13e58691abb8372c3a11f980
from pathlib import Path

import pytest

import project_config


def _same(a, b):
    assert a is not None
    return Path(a).resolve() == Path(b).resolve()


def test_ac_cfg_004_profiles_dir_search_order(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".dbt").mkdir(parents=True)
    (home / ".dbt" / "profiles.yml").write_text(
        "shop:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n      schema: main\n"
    )
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))

    # 1. Only ~/.dbt holds profiles.yml
    result1 = project_config.find_profiles_dir(str(project_dir))
    assert _same(result1, home / ".dbt")

    # 2. ~/.dmt now holds profiles.yml and wins over ~/.dbt
    (home / ".dmt").mkdir()
    (home / ".dmt" / "profiles.yml").write_text(
        "shop:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n      schema: main\n"
    )
    result2 = project_config.find_profiles_dir(str(project_dir))
    assert _same(result2, home / ".dmt")

    # 3. Explicit profiles_dir without profiles.yml raises, no fall-through
    with pytest.raises(project_config.ConfigError):
        project_config.find_profiles_dir(str(project_dir), profiles_dir=str(empty_dir))