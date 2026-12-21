# hotdocs-criterion: sha256:521f85e17f03a9a03e8f6bb84228b58bd2a253a2bffae3c1bebd62f17c73537a
"""Generated test for AC-CFG-003 (covers R-CFG-003).

render_text renders Jinja text with a context of env_var, var and target:
env_var/var resolve from the environment, cli_vars, project vars and
defaults; unset values and secret target keys raise ConfigError.
"""

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def project_dir(tmp_path):
    directory = tmp_path / "shop"
    directory.mkdir()
    project_yml = (
        "name: shop\n"
        + "config-version: 1\n"
        + "vars:\n"
        + "  region: eu\n"
    )
    (directory / "dmt_project.yml").write_text(project_yml, encoding="utf-8")
    profiles_yml = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      schema: main\n"
        + "      threads: 4\n"
        + "      host: localhost\n"
        + "      port: 5432\n"
        + "      user: shop_user\n"
        + "      password: pw\n"
        + "      dbname: shopdb\n"
    )
    (directory / "profiles.yml").write_text(profiles_yml, encoding="utf-8")
    return str(directory)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)


@pytest.fixture
def project(env, project_dir):
    return project_config.load_project(project_dir, cli_vars={"region": "us"})


def test_env_var_and_var_resolve_with_cli_override_and_default(project):
    text = '{{ env_var("SHOP_SCHEMA") }}-{{ var("region") }}-{{ var("tier", "gold") }}'
    assert project_config.render_text(text, project=project) == "analytics-us-gold"


def test_unset_env_var_raises_config_error_naming_variable(project):
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text('{{ env_var("DOES_NOT_EXIST") }}', project=project)
    assert "DOES_NOT_EXIST" in str(excinfo.value)


def test_undefined_var_raises_config_error_naming_var(project):
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text('{{ var("nope") }}', project=project)
    assert "nope" in str(excinfo.value)


def test_target_password_is_not_exposed(project, project_dir):
    target = project_config.load_target(
        project, profiles_dir=project_dir, target="dev"
    )
    # Given: the target's credentials have password "pw".
    credentials = field(target, "credentials")
    assert field(credentials, "password") == "pw"

    with pytest.raises(project_config.ConfigError):
        project_config.render_text(
            "{{ target.password }}", project=project, target=target
        )