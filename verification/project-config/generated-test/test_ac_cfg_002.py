import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


BASE_LINES = [
    "name: shop",
    "version: \"0.1.0\"",
    "config-version: 1",
    "profile: shop",
]


def _base(**overrides):
    lines = []
    for line in BASE_LINES:
        key = line.split(":", 1)[0]
        if key in overrides:
            value = overrides[key]
            if value is None:
                continue
            lines.append("%s: %s" % (key, value))
        else:
            lines.append(line)
    return "\n".join(lines) + "\n"


CASES = [
    ("invalid_yaml", "name: [\n", None),
    ("config_version_2", _base(**{"config-version": "2"}), "config-version"),
    ("missing_name", _base(name=None), "name"),
    ("bad_name", _base(name="9bad"), "name"),
    ("extra_key", _base() + "colour: red\n", "colour"),
    (
        "bad_enforcement",
        _base() + "defaults:\n  enforcement: sometimes\n",
        "enforcement",
    ),
]


@pytest.mark.parametrize(
    "label,content,expected", CASES, ids=[c[0] for c in CASES]
)
def test_load_project_rejects_invalid_project_file(tmp_path, label, content, expected):
    project_dir = tmp_path / label
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(content, encoding="utf-8")

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(project_dir))

    err = excinfo.value
    path = field(err, "path")
    message = field(err, "message")

    assert path is not None
    assert str(path).endswith("dmt_project.yml")
    assert isinstance(message, str) and message.strip()

    if expected is None:
        # YAML parse failure: message must describe the parser problem,
        # including the line it occurred on.
        assert "line" in message.lower(), message
    else:
        assert expected.lower() in message.lower(), message