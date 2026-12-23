# hotdocs-criterion: sha256:61b66770c13171a1ae7e258af9e62c81e866109e7cb3f5e340667f15b55ab3cd
import pytest

import project_config


PROJECT_YAML = (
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

COLOUR_YAML = (
    "name: shop\n"
    "config-version: 1\n"
    "models:\n"
    "  shop:\n"
    "    +tags: [a]\n"
    "    +colour: red\n"
)


def _write_project(directory, text):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text(text, encoding="utf-8")
    (directory / "models").mkdir(exist_ok=True)
    return directory


def test_ac_cfg_007_folder_config_merges_levels(tmp_path):
    project_dir = _write_project(tmp_path / "shop", PROJECT_YAML)
    project = project_config.load_project(str(project_dir))

    top = project_config.folder_config(project, "shop", "")
    finance = project_config.folder_config(project, "shop", "finance")
    ledger = project_config.folder_config(project, "shop", "finance/ledger")
    other = project_config.folder_config(project, "shop", "other")

    assert top == {"tags": ["a"], "schema": "core"}
    assert finance == {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1}}
    assert ledger == {
        "tags": ["a", "b"],
        "schema": "fin",
        "meta": {"x": 1, "y": 2},
    }
    assert other == {"tags": ["a"], "schema": "core"}


def test_ac_cfg_007_unknown_plus_key_raises_config_error(tmp_path):
    project_dir = _write_project(tmp_path / "shop", COLOUR_YAML)
    with pytest.raises(project_config.ConfigError) as excinfo:
        project = project_config.load_project(str(project_dir))
        project_config.folder_config(project, "shop", "")
    assert "colour" in str(excinfo.value)