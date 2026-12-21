# hotdocs-criterion: sha256:e118819b11ef83dcb3a659306126715cf5b771365d84b548b470266947b85c34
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


@pytest.mark.parametrize(
    "case_id,content,expected", CASES, ids=[c[0] for c in CASES]
)
def test_load_project_rejects_invalid_project_file(tmp_path, case_id, content, expected):
    project_dir = tmp_path / ("proj_" + case_id)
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
        # The YAML problem: the parser's message, including the line.
        assert "line" in message.lower()
    else:
        assert expected in message

    rendered = str(err)
    assert rendered == str(path) + ": " + message