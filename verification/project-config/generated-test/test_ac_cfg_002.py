# hotdocs-criterion: sha256:197705fe030c2799d5bded7bcbbd43e4a484733d45cd640bb9f5f6302a821c22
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
]


@pytest.mark.parametrize("label,content,expected", CASES, ids=[c[0] for c in CASES])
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
    assert isinstance(message, str)
    assert message.strip() != ""

    if expected is not None:
        assert expected in message