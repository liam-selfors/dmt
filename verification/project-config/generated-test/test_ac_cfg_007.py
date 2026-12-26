# hotdocs-criterion: sha256:4d813bf73d19d7d46a99483eed6ab2da5793def31900ce07c88537ab05ebac31
import pytest

import project_config


BASE_LINES = [
    "name: shop",
    "config-version: 1",
]

MODELS_YAML = [
    "models:",
    "  shop:",
    "    +tags: [a]",
    "    +schema: core",
    "    finance:",
    "      +tags: [b, a]",
    "      +schema: fin",
    "      +meta:",
    "        x: 1",
    "      ledger:",
    "        +meta:",
    "          y: 2",
]

COLOUR_MODELS_YAML = [
    "models:",
    "  shop:",
    "    +tags: [a]",
    "    +colour: red",
]


def write_project(project_dir, extra_lines):
    project_dir.mkdir(parents=True, exist_ok=True)
    text = "\n".join(BASE_LINES + extra_lines) + "\n"
    (project_dir / "dmt_project.yml").write_text(text, encoding="utf-8")
    (project_dir / "models").mkdir(exist_ok=True)
    return project_dir


def test_ac_cfg_007_folder_config_merges(tmp_path):
    project_dir = write_project(tmp_path / "shop", MODELS_YAML)
    project = project_config.load_project(str(project_dir))

    top = project_config.folder_config(project, "shop", "")
    assert top == {"tags": ["a"], "schema": "core"}

    finance = project_config.folder_config(project, "shop", "finance")
    assert finance == {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1}}

    ledger = project_config.folder_config(project, "shop", "finance/ledger")
    assert ledger == {
        "tags": ["a", "b"],
        "schema": "fin",
        "meta": {"x": 1, "y": 2},
    }

    other = project_config.folder_config(project, "shop", "other")
    assert other == {"tags": ["a"], "schema": "core"}


def test_ac_cfg_007_unknown_plus_key_raises(tmp_path):
    project_dir = write_project(tmp_path / "shop", COLOUR_MODELS_YAML)
    with pytest.raises(project_config.ConfigError) as excinfo:
        project = project_config.load_project(str(project_dir))
        project_config.folder_config(project, "shop", "")
    err = excinfo.value
    text = str(err) + " " + str(getattr(err, "message", ""))
    assert "colour" in text