# hotdocs-criterion: sha256:ab1a7f62d371379ad1050e40202561264694adb9b8cc229ef449fd2ae753b4fe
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
    "      host: h\n"
)


def make_project(tmp_path, profiles_text):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(profiles_text, encoding="utf-8")
    return project_dir


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return monkeypatch


def test_ac_cfg_005_target_selection(tmp_path, clean_env):
    monkeypatch = clean_env
    project_dir = make_project(tmp_path, PROFILES)
    project = project_config.load_project(str(project_dir))

    # No target: profile default "dev"
    dev = project_config.load_target(project)
    assert field(dev, "target_name") == "dev"
    assert field(dev, "profile_name") == "shop"
    assert field(dev, "type") == "duckdb"
    assert field(dev, "schema") == "main"
    assert field(dev, "credentials") == {"path": "dev.duckdb"}
    assert field(dev, "threads") == 4

    # Explicit target="prod"
    prod = project_config.load_target(project, target="prod")
    assert field(prod, "target_name") == "prod"
    assert field(prod, "type") == "postgres"
    assert field(prod, "schema") == "core"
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


def test_ac_cfg_005_invalid_adapter_type(tmp_path, clean_env):
    project_dir = make_project(tmp_path, MYSQL_PROFILES)
    project = project_config.load_project(str(project_dir))

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project)
    assert "duckdb" in str(excinfo.value)