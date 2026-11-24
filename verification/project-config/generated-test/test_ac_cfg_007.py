# hotdocs-criterion: sha256:500ad59f6ee8c232b4644e4dcfd092c2791dac204c19cf7afcdeb18301106f55
import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


BASE_YAML = (
    "name: shop\n"
    "config-version: 1\n"
)

MODELS_YAML = (
    "models:\n"
    "  shop:\n"
    "    \"+tags\":\n"
    "      - a\n"
    "    \"+schema\": core\n"
    "    finance:\n"
    "      \"+tags\":\n"
    "        - b\n"
    "        - a\n"
    "      \"+schema\": fin\n"
    "      \"+meta\":\n"
    "        x: 1\n"
    "      ledger:\n"
    "        \"+meta\":\n"
    "          y: 2\n"
)

COLOUR_YAML = (
    "models:\n"
    "  shop:\n"
    "    \"+tags\":\n"
    "      - a\n"
    "    \"+schema\": core\n"
    "    \"+colour\": red\n"
)


def _write_project(tmp_path, dirname, extra):
    project_dir = tmp_path / dirname
    project_dir.mkdir()
    (project_dir / "models").mkdir()
    (project_dir / "dmt_project.yml").write_text(BASE_YAML + extra)
    return project_dir


def test_ac_cfg_007_folder_config_merges_nested_levels(tmp_path):
    project_dir = _write_project(tmp_path, "shop", MODELS_YAML)
    project = project_config.load_project(str(project_dir))

    top = project_config.folder_config(project, "shop", "")
    finance = project_config.folder_config(project, "shop", "finance")
    ledger = project_config.folder_config(project, "shop", "finance/ledger")
    other = project_config.folder_config(project, "shop", "other")

    assert dict(top) == {"tags": ["a"], "schema": "core"}
    assert dict(finance) == {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1}}
    assert dict(ledger) == {
        "tags": ["a", "b"],
        "schema": "fin",
        "meta": {"x": 1, "y": 2},
    }
    assert dict(other) == {"tags": ["a"], "schema": "core"}


def test_ac_cfg_007_unknown_plus_key_raises_config_error(tmp_path):
    project_dir = _write_project(tmp_path, "shop_colour", COLOUR_YAML)
    with pytest.raises(project_config.ConfigError) as excinfo:
        project = project_config.load_project(str(project_dir))
        project_config.folder_config(project, "shop", "")
    err = excinfo.value
    text = str(err) + " " + str(field(err, "message"))
    assert "colour" in text