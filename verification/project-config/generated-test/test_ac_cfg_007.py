# hotdocs-criterion: sha256:4db5272b45ee5b133a13142e12b6f9f31f25483512cc115dc1a6a8f79c1f8e44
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


def _write_project(tmp_path, extra):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "models").mkdir()
    text = "name: shop\n" + "config-version: 1\n" + extra
    (project_dir / "dmt_project.yml").write_text(text, encoding="utf-8")
    return str(project_dir)


def _plain(result):
    assert isinstance(result, dict)
    return dict(result)


def test_ac_cfg_007_folder_config_merges_folder_levels(tmp_path):
    project_dir = _write_project(tmp_path, MODELS_BLOCK)
    project = project_config.load_project(project_dir)

    top = _plain(project_config.folder_config(project, "shop", ""))
    finance = _plain(project_config.folder_config(project, "shop", "finance"))
    ledger = _plain(project_config.folder_config(project, "shop", "finance/ledger"))
    other = _plain(project_config.folder_config(project, "shop", "other"))

    assert top == {"tags": ["a"], "schema": "core"}
    assert finance == {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1}}
    assert ledger == {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1, "y": 2}}
    assert other == {"tags": ["a"], "schema": "core"}


def test_ac_cfg_007_unknown_plus_key_raises_config_error(tmp_path):
    models = (
        "models:\n"
        "  shop:\n"
        "    +tags: [a]\n"
        "    +schema: core\n"
        "    +colour: red\n"
    )
    project_dir = _write_project(tmp_path, models)

    with pytest.raises(project_config.ConfigError) as excinfo:
        project = project_config.load_project(project_dir)
        project_config.folder_config(project, "shop", "")

    err = excinfo.value
    text = str(err) + " " + str(getattr(err, "message", ""))
    assert "colour" in text