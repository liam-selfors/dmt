# hotdocs-criterion: sha256:c37ea94b6362a9e942ed8785014e380525b5e1998eca9fbba313600bca2d030a
import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


@pytest.fixture
def project_and_target(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write(
        str(project_dir / "dmt_project.yml"),
        "name: shop\n"
        "config-version: 1\n"
        "vars:\n"
        "  region: " + repr("eu") + "\n",
    )

    profiles_dir = tmp_path / "profiles"
    profiles_dir.mkdir()
    _write(
        str(profiles_dir / "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      threads: 4\n"
        "      path: dev.duckdb\n"
        "      password: " + repr("pw") + "\n",
    )

    project = project_config.load_project(str(project_dir), cli_vars={"region": "us"})
    assert field(project, "vars") == {"region": "eu"}
    assert field(project, "cli_vars") == {"region": "us"}

    target = project_config.load_target(
        project, profiles_dir=str(profiles_dir), target="dev"
    )
    assert field(target, "credentials").get("password") == "pw"
    return project, target


def test_ac_cfg_003_render_text_context(project_and_target):
    project, target = project_and_target

    first = project_config.render_text(
        '{{ env_var("SHOP_SCHEMA") }}-{{ var("region") }}-{{ var("tier", "gold") }}',
        project=project,
    )
    assert first == "analytics-us-gold"

    with pytest.raises(project_config.ConfigError) as exc2:
        project_config.render_text('{{ env_var("DOES_NOT_EXIST") }}', project=project)
    assert "DOES_NOT_EXIST" in str(exc2.value)
    assert "DOES_NOT_EXIST" in str(exc2.value.message)

    with pytest.raises(project_config.ConfigError) as exc3:
        project_config.render_text('{{ var("nope") }}', project=project)
    assert "nope" in str(exc3.value)
    assert "nope" in str(exc3.value.message)

    with pytest.raises(project_config.ConfigError):
        project_config.render_text(
            "{{ target.password }}", project=project, target=target
        )