# hotdocs-criterion: sha256:e99062e8fab772b0f9982c85cca492ba0e885a5f49f36553c9d68d911d7a70ef
import pytest

import project_config
from project_config import ConfigError, folder_config, load_project


MINIMAL = "name: shop\nconfig-version: 1\n"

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


def _write_project(tmp_path, body):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(MINIMAL + body, encoding="utf-8")
    return str(project_dir)


def _as_dict(value):
    assert isinstance(value, dict)
    return dict(value)


def test_folder_config_merges_nested_folder_config(tmp_path):
    project_dir = _write_project(tmp_path, MODELS_YAML)
    project = load_project(project_dir)

    top = _as_dict(folder_config(project, "shop", ""))
    finance = _as_dict(folder_config(project, "shop", "finance"))
    ledger = _as_dict(folder_config(project, "shop", "finance/ledger"))
    other = _as_dict(folder_config(project, "shop", "other"))

    assert top == {"tags": ["a"], "schema": "core"}
    assert finance == {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1}}
    assert ledger == {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1, "y": 2}}
    assert other == {"tags": ["a"], "schema": "core"}


def test_folder_config_unknown_plus_key_raises_config_error(tmp_path):
    body = MODELS_YAML + "    \"+colour\": red\n"
    project_dir = _write_project(tmp_path, body)

    with pytest.raises(ConfigError) as excinfo:
        project = load_project(project_dir)
        folder_config(project, "shop", "")

    err = excinfo.value
    text = str(err) + " " + str(getattr(err, "message", ""))
    assert "colour" in text