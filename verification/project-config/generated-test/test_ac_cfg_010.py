# hotdocs-criterion: sha256:ca912542c6d2ece914da2c6896f9b9d70a92f9a553e4e1f06aa28d9a478d77e4
"""AC-CFG-010: render_text is sandboxed and exposes only env_var, var and target.

Covers: R-CFG-003
"""
import pytest

import project_config


SOURCE_NAME = "models/sandboxed.yml"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    text = (
        "name: shop\n"
        "config-version: 1\n"
        "vars:\n"
        "  region: eu\n"
    )
    (project_dir / "dmt_project.yml").write_text(text, encoding="utf-8")
    proj = project_config.load_project(str(project_dir))
    assert field(proj, "vars") == {"region": "eu"}
    return proj


def test_render_text_allowed_constructs(project):
    template = (
        '{{ 7 * 7 }} {{ env_var("SHOP_SCHEMA") | upper }} {{ var("region") }} '
        '{% for c in ["a", "b"] %}{{ c }}{% endfor %}'
    )
    result = project_config.render_text(
        template, project=project, source_name=SOURCE_NAME
    )
    assert result == "49 ANALYTICS eu ab"


@pytest.mark.parametrize(
    "template",
    [
        "{{ lipsum }}",
        "{{ range(3) | list }}",
        "{{ var.__name__ }}",
        "{% set x = [] %}{{ x.append(1) }}",
    ],
)
def test_render_text_sandbox_violations_raise_config_error(project, template):
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text(
            template, project=project, source_name=SOURCE_NAME
        )
    err = excinfo.value
    assert err.path == SOURCE_NAME
    assert err.message
    assert str(err) == SOURCE_NAME + ": " + err.message