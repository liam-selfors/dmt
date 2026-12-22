# hotdocs-criterion: sha256:690b4f12522656466c13c3e020de2dab5a81087797d49b8e7e8c6394f99cec94
"""AC-CFG-003: render_text exposes env_var, var and target, and raises
ConfigError for unset env vars, undefined vars and secret target keys."""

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
    "      schema: main\n"
    "      threads: 4\n"
    "      host: localhost\n"
    "      user: someone\n"
    "      password: pw\n"
    "      dbname: shopdb\n"
)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)
    monkeypatch.delenv("VAR-DMT-PROFILES-DIR", raising=False)
    monkeypatch.delenv("VAR-DMT-TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)


@pytest.fixture
def project(tmp_path, env):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(PROJECT_YML)
    return project_config.load_project(str(project_dir), cli_vars={"region": "us"})


@pytest.fixture
def target(tmp_path, project):
    profiles_dir = tmp_path / "profiles"
    profiles_dir.mkdir()
    (profiles_dir / "profiles.yml").write_text(PROFILES_YML)
    tgt = project_config.load_target(
        project, profiles_dir=str(profiles_dir), target="dev"
    )
    assert field(tgt, "credentials")["password"] == "pw"
    return tgt


def test_env_var_and_var_render(project):
    text = (
        '{{ env_var("SHOP_SCHEMA") }}-{{ var("region") }}-'
        '{{ var("tier", "gold") }}'
    )
    assert project_config.render_text(text, project=project) == "analytics-us-gold"


def test_unset_env_var_raises(project):
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text('{{ env_var("DOES_NOT_EXIST") }}', project=project)
    assert "DOES_NOT_EXIST" in str(excinfo.value)


def test_undefined_var_raises(project):
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.render_text('{{ var("nope") }}', project=project)
    assert "nope" in str(excinfo.value)


def test_target_password_is_not_exposed(project, target):
    with pytest.raises(project_config.ConfigError):
        project_config.render_text(
            "{{ target.password }}", project=project, target=target
        )