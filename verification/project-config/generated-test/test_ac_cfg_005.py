# hotdocs-criterion: sha256:6a58a1a8744294e8cab19ec4d6a1a7860b7ba7f8bd7419a99bd89cc02cbf6dd1
import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
    "      host: h\n"
)


def write_project(project_dir, profiles_text):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(profiles_text, encoding="utf-8")


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return monkeypatch


def test_ac_cfg_005_target_selection(tmp_path, clean_env):
    monkeypatch = clean_env
    project_dir = tmp_path / "shop"
    write_project(project_dir, PROFILES_YML)

    project = project_config.load_project(str(project_dir))

    # No target: profile default (dev)
    t_default = project_config.load_target(project)
    assert field(t_default, "target_name") == "dev"
    assert field(t_default, "credentials") == {"path": "dev.duckdb"}
    assert field(t_default, "threads") == 4
    assert field(t_default, "type") == "duckdb"
    assert field(t_default, "schema") == "main"

    # Explicit target="prod"
    t_prod = project_config.load_target(project, target="prod")
    assert field(t_prod, "target_name") == "prod"
    assert field(t_prod, "database") == "dw"

    # DMT_TARGET=prod with no target argument
    monkeypatch.setenv("DMT_TARGET", "prod")
    t_env = project_config.load_target(project)
    assert field(t_env, "target_name") == "prod"
    monkeypatch.delenv("DMT_TARGET", raising=False)

    # Unknown target "qa"
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project, target="qa")
    assert "qa" in str(excinfo.value)


def test_ac_cfg_005_invalid_adapter_type(tmp_path, clean_env):
    project_dir = tmp_path / "shop_mysql"
    write_project(project_dir, MYSQL_PROFILES_YML)

    project = project_config.load_project(str(project_dir))

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project)
    assert "duckdb" in str(excinfo.value)