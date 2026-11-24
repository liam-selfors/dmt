# hotdocs-criterion: sha256:792c48a5758d3c64c6ef74aae28600950919da0bdbf2cf9d5c0d4ac7bf27aa4e
import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CASES = [
    ("invalid-yaml", "name: [\n", None),
    ("config-version-2", "name: shop\nconfig-version: 2\n", "config-version"),
    ("missing-name", "config-version: 1\n", "name"),
    ("bad-name", "name: \"9bad\"\nconfig-version: 1\n", "name"),
    ("extra-key", "name: shop\nconfig-version: 1\ncolour: red\n", "colour"),
    (
        "bad-enforcement",
        "name: shop\nconfig-version: 1\ndefaults:\n  enforcement: sometimes\n",
        "enforcement",
    ),
]


@pytest.mark.parametrize("label,content,needle", CASES, ids=[c[0] for c in CASES])
def test_ac_cfg_002_invalid_project_files_raise_config_error(tmp_path, label, content, needle):
    project_dir = tmp_path / label
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(content, encoding="utf-8")

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(project_dir))

    err = excinfo.value
    path = field(err, "path")
    message = field(err, "message")

    assert path is not None
    assert str(path).replace("\\", "/").endswith("dmt_project.yml")
    assert isinstance(message, str) and message

    if needle is None:
        # The YAML parser problem, including its line, is reported.
        assert "line" in message.lower()
    else:
        assert needle in message