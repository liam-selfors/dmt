# hotdocs-criterion: sha256:b1d4336566313610625cd71fe527de2b959ead33b2978af23dbca942f101a312
import pytest

import project_config


PROJECT_YML = (
    "name: shop\n"
    "config-version: 1\n"
    "models:\n"
    "  shop:\n"
    "    +tags: [\"a\"]\n"
    "    +schema: core\n"
    "    finance:\n"
    "      +tags: [\"b\", \"a\"]\n"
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
    "    +tags: [\"a\"]\n"
    "    +colour: red\n"
)


def _write_project(tmp_path, name, text):
    project_dir = tmp_path / name
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(text, encoding="utf-8")
    return str(project_dir)


def test_folder_config_merges_nested_folder_config(tmp_path):
    project = project_config.load_project(_write_project(tmp_path, "shop", PROJECT_YML))

    assert project_config.folder_config(project, "shop", "") == {
        "tags": ["a"],
        "schema": "core",
    }
    assert project_config.folder_config(project, "shop", "finance") == {
        "tags": ["a", "b"],
        "schema": "fin",
        "meta": {"x": 1},
    }
    assert project_config.folder_config(project, "shop", "finance/ledger") == {
        "tags": ["a", "b"],
        "schema": "fin",
        "meta": {"x": 1, "y": 2},
    }
    assert project_config.folder_config(project, "shop", "other") == {
        "tags": ["a"],
        "schema": "core",
    }


def test_folder_config_unknown_plus_key_raises_config_error(tmp_path):
    project_dir = _write_project(tmp_path, "shop_colour", COLOUR_YML)
    with pytest.raises(project_config.ConfigError) as excinfo:
        project = project_config.load_project(project_dir)
        project_config.folder_config(project, "shop", "")
    assert "colour" in str(excinfo.value)