# hotdocs-criterion: sha256:098d62d57d5c2d9e7fa20e40b09d74b68c84b666776d2b372d6885e1a01b22a9
"""AC-CFG-003: render_text Jinja context (env_var, var, target) and errors."""

import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROJECT_YML = (
    "name: shop\n"
    "config-version: 1\n"
    "vars:\n"
    "  region: eu\n"
)

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: postgres\n"
    "      host: localhost\n"
    "      user: alice\n"
    "      password: pw\n"
    "      dbname: shopdb\n"
    "      schema: public\n"
    "      threads: 2\n"
)


@pytest.fixture
def project_dir(tmp_path):
    d = tmp_path / "proj"
    d.mkdir()
    (d / "dmt_project.yml").write_text(PROJECT_YML, encoding="utf-8")
    (d / "profiles.yml").write_text(PROFILES_YML, encoding="utf-8")
    return d


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)
    monkeypatch.delenv("VAR-DMT-PROFILES-DIR", raising=False)
    monkeypatch.delenv("VAR-DMT-TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)


@pytest.fixture
def project(project_dir, env):
    proj = project_config.load_project(str(project_dir), cli_vars={"region": "us"})
    assert field(proj, "vars") == {"region": "eu"}
    assert field(proj, "cli_vars") == {"region": "us"}
    return proj


def test_env_var_and_var_resolution(project):
    text = '{{ env_var("SHOP_SCHEMA") }}-{{ var("region") }}-{{ var("tier", "gold") }}'
    assert project_config.render_text(text, project=project) == "analytics-us-gold"


def test_unset_env_var_raises_config_error(project):
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text('{{ env_var("DOES_NOT_EXIST") }}', project=project)
    assert "DOES_NOT_EXIST" in str(excinfo.value)


def test_undefined_var_raises_config_error(project):
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text('{{ var("nope") }}', project=project)
    assert "nope" in str(excinfo.value)


def test_target_password_not_exposed(project, project_dir):
    target = project_config.load_target(
        project, profiles_dir=str(project_dir), target="dev"
    )
    creds = field(target, "credentials")
    assert creds["password"] == "pw"
    with pytest.raises(project_config.ConfigError):
        project_config.render_text(
            "{{ target.password }}", project=project, target=target
        )