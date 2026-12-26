# hotdocs-criterion: sha256:05c80df347e99450942b6c467d2bfc69a2b446f469e707f25c00829cc746187e
import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_project(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    content = (
        "name: shop\n"
        "config-version: 1\n"
        "vars:\n"
        "  region: eu\n"
    )
    (project_dir / "dmt_project.yml").write_text(content)
    return project_config.load_project(str(project_dir))


def test_ac_cfg_010_render_text_context_and_sandbox(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    project = _make_project(tmp_path)

    template = (
        '{{ 7 * 7 }} {{ env_var("SHOP_SCHEMA") | upper }} {{ var("region") }} '
        '{% for c in ["a", "b"] %}{{ c }}{% endfor %}'
    )
    result = project_config.render_text(template, project=project)
    assert result == "49 ANALYTICS eu ab"

    source_name = "models/sandbox_probe.yml"
    forbidden = [
        "{{ lipsum }}",
        "{{ range(3) | list }}",
        "{{ var.__name__ }}",
        "{% set x = [] %}{{ x.append(1) }}",
    ]
    for text in forbidden:
        with pytest.raises(project_config.ConfigError) as excinfo:
            project_config.render_text(
                text, project=project, source_name=source_name
            )
        assert field(excinfo.value, "path") == source_name, text