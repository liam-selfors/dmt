# hotdocs-criterion: sha256:1275f20a97ec6dce79e443081d95db38ca1355798033a4550865f8c44ec4907c
"""AC-CFG-002: load_project rejects invalid dmt_project.yml files with ConfigError.

Covers: R-CFG-002
"""

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CASES = [
    (
        "invalid_yaml",
        "name: [\n",
        None,
    ),
    (
        "config_version_2",
        "name: shop\nconfig-version: 2\n",
        "config-version",
    ),
    (
        "missing_name",
        "config-version: 1\n",
        "name",
    ),
    (
        "bad_name",
        "name: \"9bad\"\nconfig-version: 1\n",
        "name",
    ),
    (
        "extra_key",
        "name: shop\nconfig-version: 1\ncolour: red\n",
        "colour",
    ),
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


@pytest.mark.parametrize(
    "content,expected",
    [(c[1], c[2]) for c in CASES],
    ids=[c[0] for c in CASES],
)
def test_load_project_rejects_invalid_project_file(tmp_path, content, expected):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(content, encoding="utf-8")

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(project_dir))

    err = excinfo.value
    path = field(err, "path")
    message = field(err, "message")

    assert path is not None
    assert str(path).endswith("dmt_project.yml")

    assert message is not None
    message = str(message)
    assert message.strip() != ""

    if expected is None:
        # The YAML problem: the parser's message, including the line.
        assert "line" in message.lower()
    else:
        assert expected in message