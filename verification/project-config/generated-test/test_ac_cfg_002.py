# hotdocs-criterion: sha256:fec80223fbf7a7ffb1b687199eb92640d11b4a1cd25c5a758f2e0bd811d79b1c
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


def _write_project(tmp_path, case_id, content):
    project_dir = tmp_path / case_id
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(content, encoding="utf-8")
    return project_dir


@pytest.mark.parametrize("case_id,content,expected", CASES, ids=[c[0] for c in CASES])
def test_load_project_raises_config_error(tmp_path, case_id, content, expected):
    project_dir = _write_project(tmp_path, case_id, content)

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(project_dir))

    err = excinfo.value
    path = field(err, "path")
    message = field(err, "message")

    assert path is not None
    assert str(path).endswith("dmt_project.yml")
    assert isinstance(message, str) and message.strip()

    if expected is None:
        # The YAML problem: the parser's description, including the line.
        assert "line" in message.lower()
    else:
        assert expected in message

    assert str(err).startswith(str(path))
    assert message in str(err)