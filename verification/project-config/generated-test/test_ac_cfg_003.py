# hotdocs-criterion: sha256:37f7491f39892f13e371ecea53e7071cc29e330626503759302cbf1965cd6bd8
import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write(
        str(project_dir / "dmt_project.yml"),
        "name: shop\n"
        "config-version: 1\n"
        "vars:\n"
        "  region: eu\n",
    )
    return project_dir


def _make_profiles(tmp_path):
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
        "      threads: 1\n"
        "      path: dev.duckdb\n"
        "      password: pw\n",
    )
    return profiles_dir


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)
    return monkeypatch


def test_ac_cfg_003_render_text_context(tmp_path, env):
    project_dir = _make_project(tmp_path)
    project = project_config.load_project(str(project_dir), cli_vars={"region": "us"})

    assert field(project, "vars") == {"region": "eu"}
    assert field(project, "cli_vars") == {"region": "us"}

    # First: env_var, var with cli override, var with default.
    text1 = (
        '{{ env_var("SHOP_SCHEMA") }}-{{ var("region") }}-{{ var("tier", "gold") }}'
    )
    assert project_config.render_text(text1, project=project) == "analytics-us-gold"

    # Second: unset env var without default.
    with pytest.raises(project_config.ConfigError) as exc2:
        project_config.render_text('{{ env_var("DOES_NOT_EXIST") }}', project=project)
    assert "DOES_NOT_EXIST" in str(exc2.value)

    # Third: undefined var.
    with pytest.raises(project_config.ConfigError) as exc3:
        project_config.render_text('{{ var("nope") }}', project=project)
    assert "nope" in str(exc3.value)

    # Fourth: target.password is not exposed.
    profiles_dir = _make_profiles(tmp_path)
    target = project_config.load_target(
        project, profiles_dir=str(profiles_dir), target="dev"
    )
    assert field(target, "credentials").get("password") == "pw"

    with pytest.raises(project_config.ConfigError):
        project_config.render_text(
            "{{ target.password }}", project=project, target=target
        )