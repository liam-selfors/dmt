# hotdocs-criterion: sha256:74c9814eda31fda5e154a5d43715aec23bf9b0d1fc29481ae9b397f938fccead
import pytest

import project_config


PROJECT_YML = (
    "name: shop\n"
    "config-version: 1\n"
    "models:\n"
    "  shop:\n"
    "    +tags: [a]\n"
    "    +schema: core\n"
    "    finance:\n"
    "      +tags: [b, a]\n"
    "      +schema: fin\n"
    "      +meta:\n"
    "        x: 1\n"
    "      ledger:\n"
    "        +meta:\n"
    "          y: 2\n"
)

COLOUR_YML = (
    "name: shop\n"
    "config-version: 1\n"
    "models:\n"
    "  shop:\n"
    "    +tags: [a]\n"
    "    +colour: red\n"
)


def _write_project(tmp_path, name, text):
    project_dir = tmp_path / name
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(text, encoding="utf-8")
    (project_dir / "models").mkdir()
    return project_dir


def test_ac_cfg_007_folder_config_merging(tmp_path):
    project_dir = _write_project(tmp_path, "shop_project", PROJECT_YML)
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


def test_ac_cfg_007_unknown_plus_key_raises(tmp_path):
    project_dir = _write_project(tmp_path, "colour_project", COLOUR_YML)
    with pytest.raises(project_config.ConfigError) as excinfo:
        project = project_config.load_project(str(project_dir))
        project_config.folder_config(project, "shop", "")
    assert "colour" in str(excinfo.value)