# hotdocs-criterion: sha256:8428dde750a599ba9655dd5b9577863e83cfa9b1d6cc24e776fb12fbb9d20716
"""AC-CFG-002: load_project raises ConfigError for each malformed dmt_project.yml.

Covers: R-CFG-002
"""

import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


INVALID_YAML = "name: [\n"
BAD_CONFIG_VERSION = "name: shop\n" + "config-version: 2\n"
MISSING_NAME = "config-version: 1\n"
BAD_NAME = 'name: "9bad"\n' + "config-version: 1\n"
EXTRA_KEY = "name: shop\n" + "config-version: 1\n" + "colour: red\n"
BAD_ENFORCEMENT = (
    "name: shop\n"
    + "config-version: 1\n"
    + "defaults:\n"
    + "  enforcement: sometimes\n"
)


def _write_project(tmp_path, dirname, text):
    project_dir = tmp_path / dirname
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(text, encoding="utf-8")
    return str(project_dir)


def _load_expecting_error(project_dir):
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(project_dir)
    err = excinfo.value
    path = field(err, "path")
    message = field(err, "message")
    assert path is not None, "ConfigError.path must be the project file"
    assert str(path).endswith("dmt_project.yml"), path
    assert isinstance(message, str)
    assert message.strip() != ""
    return path, message


def test_invalid_yaml_raises_config_error_with_parser_problem(tmp_path):
    project_dir = _write_project(tmp_path, "invalid_yaml", INVALID_YAML)
    path, message = _load_expecting_error(project_dir)
    # The message carries the parser's problem and the line it occurred on.
    assert any(ch.isdigit() for ch in message), message


@pytest.mark.parametrize(
    "dirname, text, expected",
    [
        ("bad_config_version", BAD_CONFIG_VERSION, "config-version"),
        ("missing_name", MISSING_NAME, "name"),
        ("bad_name", BAD_NAME, "name"),
        ("extra_key", EXTRA_KEY, "colour"),
        ("bad_enforcement", BAD_ENFORCEMENT, "enforcement"),
    ],
)
def test_invalid_project_file_raises_config_error(tmp_path, dirname, text, expected):
    project_dir = _write_project(tmp_path, dirname, text)
    path, message = _load_expecting_error(project_dir)
    assert expected in message, message


def test_all_six_files_each_raise_with_path_of_their_own_file(tmp_path):
    cases = [
        ("p1", INVALID_YAML, None),
        ("p2", BAD_CONFIG_VERSION, "config-version"),
        ("p3", MISSING_NAME, "name"),
        ("p4", BAD_NAME, "name"),
        ("p5", EXTRA_KEY, "colour"),
        ("p6", BAD_ENFORCEMENT, "enforcement"),
    ]
    for dirname, text, expected in cases:
        project_dir = _write_project(tmp_path, dirname, text)
        path, message = _load_expecting_error(project_dir)
        assert os.path.basename(str(path)) == "dmt_project.yml"
        if expected is not None:
            assert expected in message, message