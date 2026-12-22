# hotdocs-criterion: sha256:ff83a7ee364e019d4b9e67820b229de89950943d584d9e5dd40649ed574a6b68
import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROFILES_SHOP = (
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

PROFILES_MYSQL = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: mysql\n"
    "      schema: main\n"
    "      host: h\n"
)


def _make_project(directory, profiles_text):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (directory / "profiles.yml").write_text(profiles_text)
    return directory


@pytest.fixture
def clean_env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    return monkeypatch


def test_ac_cfg_005_load_target_selection_and_errors(tmp_path, clean_env):
    monkeypatch = clean_env
    proj_dir = _make_project(tmp_path / "shop", PROFILES_SHOP)
    project = project_config.load_project(str(proj_dir))

    # No target: profile default "dev"
    dev = project_config.load_target(project)
    assert field(dev, "target_name") == "dev"
    assert field(dev, "type") == "duckdb"
    assert field(dev, "schema") == "main"
    assert field(dev, "credentials") == {"path": "dev.duckdb"}
    assert field(dev, "threads") == 4

    # Explicit target="prod"
    prod = project_config.load_target(project, target="prod")
    assert field(prod, "target_name") == "prod"
    assert field(prod, "database") == "dw"

    # DMT_TARGET=prod with no target argument
    monkeypatch.setenv("DMT_TARGET", "prod")
    prod_env = project_config.load_target(project)
    assert field(prod_env, "target_name") == "prod"
    monkeypatch.delenv("DMT_TARGET", raising=False)

    # Unknown target "qa"
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project, target="qa")
    assert "qa" in str(excinfo.value)


def test_ac_cfg_005_invalid_adapter_type_lists_valid_types(tmp_path, clean_env):
    proj_dir = _make_project(tmp_path / "shop_mysql", PROFILES_MYSQL)
    project = project_config.load_project(str(proj_dir))

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project)
    assert "duckdb" in str(excinfo.value)