# hotdocs-criterion: sha256:1a6c39c3a422b3bbf42a026b04096cbe4cdffb0775591dc6b6a30103c5c800ad
"""AC-CFG-002: load_project raises ConfigError for each invalid dmt_project.yml."""

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CASES = [
    ("invalid_yaml", "name: [\n", None),
    ("config_version_2", "name: shop\nconfig-version: 2\n", "config-version"),
    ("missing_name", "config-version: 1\n", "name"),
    ("bad_name", "name: 9bad\nconfig-version: 1\n", "name"),
    ("extra_key", "name: shop\nconfig-version: 1\ncolour: red\n", "colour"),
    (
        "bad_enforcement",
        "name: shop\nconfig-version: 1\ndefaults:\n  enforcement: sometimes\n",
        "enforcement",
    ),
    (
        "bad_constraint_validation",
        "name: shop\nconfig-version: 1\ndefaults:\n  constraint_validation: later\n",
        "constraint_validation",
    ),
]


@pytest.mark.parametrize("case_id,content,expected", CASES, ids=[c[0] for c in CASES])
def test_ac_cfg_002_invalid_project_raises_config_error(tmp_path, case_id, content, expected):
    project_dir = tmp_path / case_id
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(content, encoding="utf-8")

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(project_dir))

    err = excinfo.value
    path = field(err, "path")
    message = field(err, "message")

    assert path is not None
    assert str(path).endswith("dmt_project.yml"), path
    assert isinstance(message, str) and message.strip(), message

    if expected is None:
        # The YAML problem: the message includes the parser problem and line.
        assert "line" in message.lower(), message
    else:
        assert expected in message, message