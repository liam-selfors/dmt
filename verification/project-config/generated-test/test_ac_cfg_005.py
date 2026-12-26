# hotdocs-criterion: sha256:2296007f31ee3532fb2c39182523710b228abf6b6036f8d5c14975dcbf4cb4ae
import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROFILES = (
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

MYSQL_PROFILES = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: mysql\n"
    "      schema: main\n"
)


def make_project(project_dir, profiles_text):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(profiles_text, encoding="utf-8")
    return project_config.load_project(str(project_dir))


@pytest.fixture
def clean_env(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return monkeypatch


def test_ac_cfg_005_target_selection(tmp_path, clean_env):
    monkeypatch = clean_env
    project = make_project(tmp_path / "shop", PROFILES)

    # No target: profile default "dev"
    dev = project_config.load_target(project)
    assert field(dev, "target_name") == "dev"
    assert field(dev, "credentials") == {"path": "dev.duckdb"}
    assert field(dev, "threads") == 4

    # Explicit target="prod"
    prod = project_config.load_target(project, target="prod")
    assert field(prod, "target_name") == "prod"
    assert field(prod, "database") == "dw"

    # DMT_TARGET=prod, no target argument
    monkeypatch.setenv("DMT_TARGET", "prod")
    prod_env = project_config.load_target(project)
    assert field(prod_env, "target_name") == "prod"
    monkeypatch.delenv("DMT_TARGET", raising=False)

    # Missing target "qa"
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project, target="qa")
    assert "qa" in str(excinfo.value)


def test_ac_cfg_005_invalid_adapter_type(tmp_path, clean_env):
    project = make_project(tmp_path / "shop", MYSQL_PROFILES)
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project)
    assert "duckdb" in str(excinfo.value)