# hotdocs-criterion: sha256:dda199b60d31da4f476e7b856dbe5492cd3968bf6071d78c24e81d3489a508c0
import os

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)

    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write(
        str(project_dir / "dmt_project.yml"),
        "name: shop\n"
        + "config-version: 1\n"
        + "vars:\n"
        + "  region: eu\n",
    )

    profiles_dir = tmp_path / "profiles"
    profiles_dir.mkdir()
    _write(
        str(profiles_dir / "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      schema: main\n"
        + "      threads: 4\n"
        + "      host: localhost\n"
        + "      user: u\n"
        + "      password: pw\n"
        + "      dbname: shopdb\n",
    )

    project = project_config.load_project(str(project_dir), cli_vars={"region": "us"})
    return project, str(profiles_dir)


def test_first_template_renders_env_var_cli_var_and_default(setup):
    project, _ = setup
    text = '{{ env_var("SHOP_SCHEMA") }}-{{ var("region") }}-{{ var("tier", "gold") }}'
    assert project_config.render_text(text, project=project) == "analytics-us-gold"


def test_unset_env_var_raises_config_error_naming_it(setup):
    project, _ = setup
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text('{{ env_var("DOES_NOT_EXIST") }}', project=project)
    err = excinfo.value
    assert "DOES_NOT_EXIST" in str(err) or "DOES_NOT_EXIST" in str(field(err, "message"))


def test_undefined_var_raises_config_error_naming_it(setup):
    project, _ = setup
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text('{{ var("nope") }}', project=project)
    err = excinfo.value
    assert "nope" in str(err) or "nope" in str(field(err, "message"))


def test_target_password_is_not_exposed(setup):
    project, profiles_dir = setup
    target = project_config.load_target(project, profiles_dir=profiles_dir, target="dev")
    credentials = field(target, "credentials")
    assert field(credentials, "password") == "pw"
    with pytest.raises(project_config.ConfigError):
        project_config.render_text("{{ target.password }}", project=project, target=target)