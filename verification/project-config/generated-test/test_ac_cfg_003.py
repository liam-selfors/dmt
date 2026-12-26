# hotdocs-criterion: sha256:54d3f1d72e882cc748bd523c597569929fac537a832a7fb91546ab9252d7a918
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
    "      host: localhost\n"
    "      user: someone\n"
    "      password: pw\n"
    "      dbname: shopdb\n"
    "      schema: public\n"
    "      threads: 1\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)
    monkeypatch.delenv("VAR-DMT-TARGET", raising=False)
    monkeypatch.delenv("VAR-DMT-PROFILES-DIR", raising=False)

    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(PROJECT_YML)

    profiles_dir = tmp_path / "profiles"
    profiles_dir.mkdir()
    (profiles_dir / "profiles.yml").write_text(PROFILES_YML)

    project = project_config.load_project(str(project_dir), cli_vars={"region": "us"})
    return project, str(profiles_dir)


def test_env_var_and_var_render(setup):
    project, _ = setup
    text = (
        '{{ env_var("SHOP_SCHEMA") }}-{{ var("region") }}-'
        '{{ var("tier", "gold") }}'
    )
    assert project_config.render_text(text, project=project) == "analytics-us-gold"


def test_unset_env_var_raises(setup):
    project, _ = setup
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text('{{ env_var("DOES_NOT_EXIST") }}', project=project)
    assert "DOES_NOT_EXIST" in str(excinfo.value)


def test_undefined_var_raises(setup):
    project, _ = setup
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text('{{ var("nope") }}', project=project)
    assert "nope" in str(excinfo.value)


def test_target_password_not_exposed(setup):
    project, profiles_dir = setup
    target = project_config.load_target(project, profiles_dir=profiles_dir, target="dev")
    assert field(target, "credentials")["password"] == "pw"
    with pytest.raises(project_config.ConfigError):
        project_config.render_text("{{ target.password }}", project=project, target=target)