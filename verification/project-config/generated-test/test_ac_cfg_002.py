# hotdocs-criterion: sha256:46a27dce0d75c0df561b906dc6fccacbcc6b4b363c815d67964880b31eb000dc
import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CASES = [
    ("invalid_yaml", "name: [\n", None),
    ("config_version_2", "name: shop\nconfig-version: 2\n", "config-version"),
    ("missing_name", "config-version: 1\n", "name"),
    ("bad_name", "name: \"9bad\"\nconfig-version: 1\n", "name"),
    ("extra_key", "name: shop\nconfig-version: 1\ncolour: red\n", "colour"),
    (
        "bad_enforcement",
        "name: shop\nconfig-version: 1\ndefaults:\n  enforcement: sometimes\n",
        "enforcement",
    ),
]


@pytest.mark.parametrize("label,content,expected", CASES, ids=[c[0] for c in CASES])
def test_ac_cfg_002_invalid_project_files_raise_config_error(tmp_path, label, content, expected):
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
    assert os.path.basename(str(path)) == "dmt_project.yml"

    assert isinstance(message, str)
    assert message.strip() != ""

    if expected is None:
        # The YAML problem: the parser's message, including the line.
        lowered = message.lower()
        assert "line" in lowered or "yaml" in lowered, message
    else:
        assert expected in message, message

    # str() is "<path>: <message>" when path is set
    assert str(err) == str(path) + ": " + message