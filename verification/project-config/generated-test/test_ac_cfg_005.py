# hotdocs-criterion: sha256:cc870802a716e595667e221bb0737b2b7504cfd80d9b7a1c79d982ec64eceece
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


def _make_project(base, profiles_text):
    base.mkdir(parents=True, exist_ok=True)
    (base / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (base / "profiles.yml").write_text(profiles_text)
    return base


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    yield


def test_ac_cfg_005_load_target_selection(tmp_path, monkeypatch):
    proj_dir = _make_project(tmp_path / "shop", PROFILES_YML)
    project = project_config.load_project(str(proj_dir))

    # No target: profile default "dev"
    t_default = project_config.load_target(project, profiles_dir=str(proj_dir))
    assert field(t_default, "target_name") == "dev"
    assert field(t_default, "profile_name") == "shop"
    assert field(t_default, "type") == "duckdb"
    assert field(t_default, "schema") == "main"
    assert field(t_default, "credentials") == {"path": "dev.duckdb"}
    assert field(t_default, "threads") == 4

    # Explicit target="prod"
    t_prod = project_config.load_target(
        project, profiles_dir=str(proj_dir), target="prod"
    )
    assert field(t_prod, "target_name") == "prod"
    assert field(t_prod, "type") == "postgres"
    assert field(t_prod, "schema") == "core"
    assert field(t_prod, "database") == "dw"

    # DMT_TARGET=prod with no target argument
    monkeypatch.setenv("DMT_TARGET", "prod")
    t_env = project_config.load_target(project, profiles_dir=str(proj_dir))
    assert field(t_env, "target_name") == "prod"
    monkeypatch.delenv("DMT_TARGET", raising=False)

    # Absent target "qa"
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project, profiles_dir=str(proj_dir), target="qa")
    assert "qa" in str(excinfo.value)


def test_ac_cfg_005_unknown_adapter_type_lists_valid_types(tmp_path):
    proj_dir = _make_project(tmp_path / "shop_mysql", MYSQL_PROFILES_YML)
    project = project_config.load_project(str(proj_dir))

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project, profiles_dir=str(proj_dir))
    assert "duckdb" in str(excinfo.value)