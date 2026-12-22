# hotdocs-criterion: sha256:c264c6721f9bfacd95f984242aaa8164e38fee2376e0c18d19afdc56a9229fc1
"""Acceptance test for AC-CFG-005 (covers R-CFG-005) of comp-project-config.

load_target reads profiles.yml found via find_profiles_dir, selects the
profile named by project.profile and the target named by the `target`
argument, else DMT_TARGET, else the profile's `target` key, and raises
ConfigError for a missing target or an unknown adapter type.
"""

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


def _write_minimal_project(project_dir, profiles_text):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(profiles_text, encoding="utf-8")
    return project_dir


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    return tmp_path


def test_ac_cfg_005_load_target_selection_and_errors(isolated_env, monkeypatch):
    tmp_path = isolated_env
    project_dir = _write_minimal_project(tmp_path / "shop", PROFILES_YML)
    project = project_config.load_project(str(project_dir))

    # Sanity: profiles.yml is found in the project directory.
    found = project_config.find_profiles_dir(str(project_dir))
    assert found is not None
    assert os.path.realpath(found) == os.path.realpath(str(project_dir))

    # 1. No target: the profile's default target "dev".
    dev = project_config.load_target(project)
    assert field(dev, "target_name") == "dev"
    assert field(dev, "profile_name") == "shop"
    assert field(dev, "type") == "duckdb"
    assert field(dev, "schema") == "main"
    assert field(dev, "credentials") == {"path": "dev.duckdb"}
    assert field(dev, "threads") == 4

    # 2. Explicit target="prod".
    prod = project_config.load_target(project, target="prod")
    assert field(prod, "target_name") == "prod"
    assert field(prod, "type") == "postgres"
    assert field(prod, "schema") == "core"
    assert field(prod, "database") == "dw"

    # 3. DMT_TARGET=prod and no target argument.
    monkeypatch.setenv("DMT_TARGET", "prod")
    via_env = project_config.load_target(project)
    assert field(via_env, "target_name") == "prod"
    monkeypatch.delenv("DMT_TARGET", raising=False)

    # 4. target="qa" does not exist.
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project, target="qa")
    assert "qa" in str(excinfo.value)


def test_ac_cfg_005_unknown_adapter_type_lists_valid_types(isolated_env):
    tmp_path = isolated_env
    project_dir = _write_minimal_project(tmp_path / "shop_mysql", MYSQL_PROFILES_YML)
    project = project_config.load_project(str(project_dir))

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_target(project)
    assert "duckdb" in str(excinfo.value)