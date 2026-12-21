# hotdocs-criterion: sha256:010b2b4c62edd2d6f89f4842bba72911636f198e990549a797b284c85a7557cb
"""AC-CFG-005: load_target selects the profile and target, and reports what is missing.

Covers: R-CFG-005
"""

import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROJECT_YML = "name: shop\n" + "config-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: \"dev.duckdb\"\n"
    "    prod:\n"
    "      type: postgres\n"
    "      schema: core\n"
    "      dbname: dw\n"
    "      host: h\n"
    "      password: pw\n"
)

MYSQL_PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: mysql\n"
    "      schema: main\n"
)


def _write(path, text):
    with open(str(path), "w", encoding="utf-8") as handle:
        handle.write(text)


def _make_project(base, profiles_text):
    project_dir = base / "shop"
    project_dir.mkdir()
    _write(project_dir / "dmt_project.yml", PROJECT_YML)
    _write(project_dir / "profiles.yml", profiles_text)
    return str(project_dir)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))


@pytest.fixture
def project(tmp_path):
    project_dir = _make_project(tmp_path, PROFILES_YML)
    return project_config.load_project(project_dir)


def test_no_target_uses_profile_default(project):
    result = project_config.load_target(project)
    assert field(result, "target_name") == "dev"
    assert field(result, "profile_name") == "shop"
    assert field(result, "type") == "duckdb"
    assert field(result, "schema") == "main"
    assert dict(field(result, "credentials")) == {"path": "dev.duckdb"}
    assert field(result, "threads") == 4


def test_target_argument_selects_prod(project):
    result = project_config.load_target(project, target="prod")
    assert field(result, "target_name") == "prod"
    assert field(result, "type") == "postgres"
    assert field(result, "schema") == "core"
    assert field(result, "database") == "dw"


def test_env_var_selects_prod_when_no_target_argument(project, monkeypatch):
    monkeypatch.setenv("DMT_TARGET", "prod")
    result = project_config.load_target(project)
    assert field(result, "target_name") == "prod"


def test_unknown_target_raises_config_error_mentioning_it(project):
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project, target="qa")
    assert "qa" in str(excinfo.value)


def test_unknown_adapter_type_raises_config_error_listing_valid_types(tmp_path):
    project_dir = _make_project(tmp_path, MYSQL_PROFILES_YML)
    mysql_project = project_config.load_project(project_dir)
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(mysql_project)
    assert "duckdb" in str(excinfo.value)