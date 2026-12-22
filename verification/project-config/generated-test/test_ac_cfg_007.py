# hotdocs-criterion: sha256:c1c90748a9d21fd02e38d01c288dedea6cf6adce8dbad2d151182f534c8d9988
"""AC-CFG-007: folder_config merges folder-scoped config from dmt_project.yml.

Covers: R-CFG-007
"""

import pytest

import project_config


MODELS_BLOCK = (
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

COLOUR_MODELS_BLOCK = (
    "models:\n"
    "  shop:\n"
    "    +tags: [a]\n"
    "    +schema: core\n"
    "    +colour: red\n"
)


def _write_project(directory, models_block):
    directory.mkdir(parents=True, exist_ok=True)
    text = "name: shop\n" + "config-version: 1\n" + models_block
    (directory / "dmt_project.yml").write_text(text, encoding="utf-8")
    return str(directory)


def _as_plain(value):
    if isinstance(value, dict):
        return {k: _as_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_as_plain(v) for v in value]
    return value


def test_folder_config_merges_levels(tmp_path):
    project_dir = _write_project(tmp_path / "shop", MODELS_BLOCK)
    project = project_config.load_project(project_dir)

    top = _as_plain(project_config.folder_config(project, "shop", ""))
    finance = _as_plain(project_config.folder_config(project, "shop", "finance"))
    ledger = _as_plain(project_config.folder_config(project, "shop", "finance/ledger"))
    other = _as_plain(project_config.folder_config(project, "shop", "other"))

    assert top == {"tags": ["a"], "schema": "core"}
    assert finance == {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1}}
    assert ledger == {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1, "y": 2}}
    assert other == {"tags": ["a"], "schema": "core"}


def test_unknown_plus_key_raises_config_error_naming_it(tmp_path):
    project_dir = _write_project(tmp_path / "shop", COLOUR_MODELS_BLOCK)
    with pytest.raises(project_config.ConfigError) as excinfo:
        project = project_config.load_project(project_dir)
        project_config.folder_config(project, "shop", "")
    err = excinfo.value
    text = str(err) + " " + str(getattr(err, "message", ""))
    assert "colour" in text