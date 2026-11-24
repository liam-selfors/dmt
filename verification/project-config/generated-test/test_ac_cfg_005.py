# hotdocs-criterion: sha256:42a874e4fdf9770f9aeb8a4d76dec0990d2fb85ad6d1bd65e38ec26ba7cda0fe
import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_minimal_project(project_dir, name):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n"
    )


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


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    return monkeypatch


def test_ac_cfg_005_load_target_selection_and_errors(tmp_path, clean_env):
    monkeypatch = clean_env
    project_dir = tmp_path / "shop"
    write_minimal_project(project_dir, "shop")
    (project_dir / "profiles.yml").write_text(PROFILES_YML)

    project = project_config.load_project(str(project_dir))

    # No target: the profile's default target "dev".
    dev = project_config.load_target(project)
    assert field(dev, "target_name") == "dev"
    assert field(dev, "type") == "duckdb"
    assert field(dev, "schema") == "main"
    assert dict(field(dev, "credentials")) == {"path": "dev.duckdb"}
    assert field(dev, "threads") == 4

    # Explicit target="prod".
    prod = project_config.load_target(project, target="prod")
    assert field(prod, "target_name") == "prod"
    assert field(prod, "type") == "postgres"
    assert field(prod, "database") == "dw"

    # DMT_TARGET=prod with no target argument.
    monkeypatch.setenv("DMT_TARGET", "prod")
    via_env = project_config.load_target(project)
    assert field(via_env, "target_name") == "prod"
    monkeypatch.delenv("DMT_TARGET", raising=False)

    # Unknown target "qa".
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project, target="qa")
    assert "qa" in str(excinfo.value)


def test_ac_cfg_005_unknown_adapter_type_lists_valid_types(tmp_path, clean_env):
    project_dir = tmp_path / "shop"
    write_minimal_project(project_dir, "shop")
    (project_dir / "profiles.yml").write_text(MYSQL_PROFILES_YML)

    project = project_config.load_project(str(project_dir))

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project)
    assert "duckdb" in str(excinfo.value)