# hotdocs-criterion: sha256:652a45e4667569d5e0ea6e91ec9626dcc42c0c050027f906d13df17cbaf7ed3e
import dataclasses

import pytest

import project_config


PROJECT_YML = (
    "name: shop\n"
    "config-version: 1\n"
    "models:\n"
    "  shop:\n"
    '    "+tags": ["a"]\n'
    '    "+schema": core\n'
    "    finance:\n"
    '      "+tags": ["b", "a"]\n'
    '      "+schema": fin\n'
    '      "+meta":\n'
    "        x: 1\n"
    "      ledger:\n"
    '        "+meta":\n'
    "          y: 2\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def project(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(PROJECT_YML, encoding="utf-8")
    return project_config.load_project(str(project_dir))


def with_models(project, models):
    if isinstance(project, dict):
        changed = dict(project)
        changed["models"] = models
        return changed
    return dataclasses.replace(project, models=models)


def test_project_models_loaded_as_written(project):
    assert field(project, "name") == "shop"
    assert field(project, "models") == {
        "shop": {
            "+tags": ["a"],
            "+schema": "core",
            "finance": {
                "+tags": ["b", "a"],
                "+schema": "fin",
                "+meta": {"x": 1},
                "ledger": {"+meta": {"y": 2}},
            },
        }
    }


@pytest.mark.parametrize(
    "rel_dir, expected",
    [
        ("", {"tags": ["a"], "schema": "core"}),
        ("finance", {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1}}),
        (
            "finance/ledger",
            {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1, "y": 2}},
        ),
        ("other", {"tags": ["a"], "schema": "core"}),
    ],
)
def test_folder_config_merges_levels(project, rel_dir, expected):
    result = project_config.folder_config(project, "shop", rel_dir)
    assert dict(result) == expected


def test_folder_config_does_not_mutate_project_models(project):
    project_config.folder_config(project, "shop", "finance/ledger")
    result = project_config.folder_config(project, "shop", "")
    assert dict(result) == {"tags": ["a"], "schema": "core"}
    result = project_config.folder_config(project, "shop", "finance/ledger")
    assert dict(result) == {
        "tags": ["a", "b"],
        "schema": "fin",
        "meta": {"x": 1, "y": 2},
    }


def test_unknown_plus_key_at_top_raises_config_error(project):
    models = {
        "shop": {
            "+tags": ["a"],
            "+schema": "core",
            "+colour": "red",
            "finance": {
                "+tags": ["b", "a"],
                "+schema": "fin",
                "+meta": {"x": 1},
                "ledger": {"+meta": {"y": 2}},
            },
        }
    }
    bad = with_models(project, models)
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.folder_config(bad, "shop", "")
    assert "colour" in str(excinfo.value)


def test_unknown_plus_key_in_nested_folder_raises_config_error(project):
    models = {
        "shop": {
            "+tags": ["a"],
            "+schema": "core",
            "finance": {
                "+tags": ["b", "a"],
                "+schema": "fin",
                "+meta": {"x": 1},
                "+colour": "red",
                "ledger": {"+meta": {"y": 2}},
            },
        }
    }
    bad = with_models(project, models)
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.folder_config(bad, "shop", "finance")
    assert "colour" in str(excinfo.value)