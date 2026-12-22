# hotdocs-criterion: sha256:302377319089a23b1f043f20a0411b5a4d1a8085d9929235853790d2c3989da1
"""AC-CFG-010 (covers R-CFG-003): render_text renders Jinja with the
env_var/var context and built-in filters, and is sandboxed: Jinja default
globals are undefined, underscore attributes and mutating methods fail,
each raising ConfigError with path source_name."""

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_project(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    content = (
        "name: " + "shop" + "\n"
        + "config-version: 1\n"
        + "vars:\n"
        + "  region: " + "eu" + "\n"
    )
    (project_dir / "dmt_project.yml").write_text(content, encoding="utf-8")
    return project_config.load_project(str(project_dir))


TEMPLATE = (
    '{{ 7 * 7 }} {{ env_var("SHOP_SCHEMA") | upper }} {{ var("region") }} '
    '{% for c in ["a", "b"] %}{{ c }}{% endfor %}'
)

SOURCE_NAME = "models/ac_cfg_010.yml"


def test_render_text_renders_context_literals_filters_and_loops(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    project = _make_project(tmp_path)
    assert field(project, "vars") == {"region": "eu"}

    result = project_config.render_text(
        TEMPLATE, project=project, source_name=SOURCE_NAME
    )
    assert result == "49 ANALYTICS eu ab"


@pytest.mark.parametrize(
    "text",
    [
        "{{ lipsum }}",
        "{{ range(3) | list }}",
        "{{ var.__name__ }}",
        "{% set x = [] %}{{ x.append(1) }}",
    ],
)
def test_render_text_is_sandboxed(tmp_path, monkeypatch, text):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    project = _make_project(tmp_path)

    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text(text, project=project, source_name=SOURCE_NAME)

    err = excinfo.value
    assert field(err, "path") == SOURCE_NAME
    message = field(err, "message")
    assert isinstance(message, str)
    assert message != ""
    assert str(err) == SOURCE_NAME + ": " + message