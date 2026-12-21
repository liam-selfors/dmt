# hotdocs-criterion: sha256:f703ab988157ddb71ce3e1234c34c8d215a178d8c7d8e0a3de6013cf00f0ba0c
"""AC-CFG-005: load_target selects profile and target, and validates the adapter type."""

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


def _make_project(base, profiles_text):
    project_dir = base / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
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
    return monkeypatch


def test_default_target_is_profile_target(tmp_path, clean_env):
    project_dir = _make_project(tmp_path, PROFILES_SHOP)
    project = project_config.load_project(str(project_dir))
    t = project_config.load_target(project)
    assert field(t, "target_name") == "dev"
    assert field(t, "type") == "duckdb"
    assert field(t, "schema") == "main"
    assert field(t, "credentials") == {"path": "dev.duckdb"}
    assert field(t, "threads") == 4


def test_explicit_target_argument(tmp_path, clean_env):
    project_dir = _make_project(tmp_path, PROFILES_SHOP)
    project = project_config.load_project(str(project_dir))
    t = project_config.load_target(project, target="prod")
    assert field(t, "target_name") == "prod"
    assert field(t, "database") == "dw"
    assert field(t, "type") == "postgres"
    assert field(t, "schema") == "core"


def test_env_var_selects_target(tmp_path, clean_env):
    clean_env.setenv("DMT_TARGET", "prod")
    project_dir = _make_project(tmp_path, PROFILES_SHOP)
    project = project_config.load_project(str(project_dir))
    t = project_config.load_target(project)
    assert field(t, "target_name") == "prod"


def test_missing_target_raises_naming_it(tmp_path, clean_env):
    project_dir = _make_project(tmp_path, PROFILES_SHOP)
    project = project_config.load_project(str(project_dir))
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project, target="qa")
    assert "qa" in str(excinfo.value)


def test_unknown_adapter_type_lists_valid_types(tmp_path, clean_env):
    project_dir = _make_project(tmp_path, PROFILES_MYSQL)
    project = project_config.load_project(str(project_dir))
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project)
    assert "duckdb" in str(excinfo.value)