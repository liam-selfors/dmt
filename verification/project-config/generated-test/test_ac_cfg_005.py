import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROFILES_YML = """shop:
  target: dev
  outputs:
    dev:
      type: duckdb
      schema: main
      path: "dev.duckdb"
    prod:
      type: postgres
      schema: core
      dbname: dw
      host: h
      password: pw
"""

MYSQL_PROFILES_YML = """shop:
  target: dev
  outputs:
    dev:
      type: mysql
      schema: main
      host: h
"""


def _make_project(tmp_path, profiles_text):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(profiles_text, encoding="utf-8")
    return project_dir


@pytest.fixture
def clean_env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    return monkeypatch


def test_load_target_selection_and_errors(tmp_path, clean_env):
    monkeypatch = clean_env
    project_dir = _make_project(tmp_path, PROFILES_YML)
    project = project_config.load_project(str(project_dir))

    # No target: profile default "dev"
    dev = project_config.load_target(project)
    assert field(dev, "target_name") == "dev"
    assert field(dev, "credentials") == {"path": "dev.duckdb"}
    assert field(dev, "threads") == 4

    # Explicit target="prod"
    prod = project_config.load_target(project, target="prod")
    assert field(prod, "target_name") == "prod"
    assert field(prod, "database") == "dw"

    # DMT_TARGET=prod with no target argument
    monkeypatch.setenv("DMT_TARGET", "prod")
    via_env = project_config.load_target(project)
    assert field(via_env, "target_name") == "prod"
    monkeypatch.delenv("DMT_TARGET", raising=False)

    # Unknown target "qa"
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project, target="qa")
    assert "qa" in str(excinfo.value)


def test_load_target_invalid_adapter_type_lists_valid_types(tmp_path, clean_env):
    project_dir = _make_project(tmp_path, MYSQL_PROFILES_YML)
    project = project_config.load_project(str(project_dir))

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project)
    assert "duckdb" in str(excinfo.value)