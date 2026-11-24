# hotdocs-criterion: sha256:c0e08d05ef5395f98aa10f38e89313b0c675ed1d5e58ce3bd604887577a06287
import pytest

import project_config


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
    "      schema: public\n"
    "      threads: 1\n"
    "      host: localhost\n"
    "      user: u\n"
    "      password: pw\n"
    "      dbname: db\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)


@pytest.fixture
def project(tmp_path, env):
    proj_dir = tmp_path / "proj"
    proj_dir.mkdir()
    (proj_dir / "dmt_project.yml").write_text(PROJECT_YML)
    return project_config.load_project(str(proj_dir), cli_vars={"region": "us"})


@pytest.fixture
def target(tmp_path, project):
    profiles_dir = tmp_path / "profiles"
    profiles_dir.mkdir()
    (profiles_dir / "profiles.yml").write_text(PROFILES_YML)
    t = project_config.load_target(project, profiles_dir=str(profiles_dir), target="dev")
    assert field(t, "credentials")["password"] == "pw"
    return t


def test_project_vars_and_cli_vars_loaded(project):
    assert field(project, "vars") == {"region": "eu"}
    assert field(project, "cli_vars") == {"region": "us"}


def test_render_env_var_var_and_default(project):
    text = '{{ env_var("SHOP_SCHEMA") }}-{{ var("region") }}-{{ var("tier", "gold") }}'
    assert project_config.render_text(text, project=project) == "analytics-us-gold"


def test_unset_env_var_raises(project):
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text('{{ env_var("DOES_NOT_EXIST") }}', project=project)
    assert "DOES_NOT_EXIST" in str(excinfo.value)


def test_undefined_var_raises(project):
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text('{{ var("nope") }}', project=project)
    assert "nope" in str(excinfo.value)


def test_target_password_not_exposed(project, target):
    with pytest.raises(project_config.ConfigError):
        project_config.render_text("{{ target.password }}", project=project, target=target)