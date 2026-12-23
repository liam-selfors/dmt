# hotdocs-criterion: sha256:5738c763805c179552bd3b3df756704efb5c4ab756106ca19463c4e26a1c4fd9
import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(tmp_path):
    project_dir = tmp_path / "proj"
    _write(
        project_dir / "dmt_project.yml",
        "name: shop\n"
        "config-version: 1\n"
        "vars:\n"
        "  region: eu\n",
    )
    return project_dir


def _make_profiles(tmp_path):
    profiles_dir = tmp_path / "profiles"
    _write(
        profiles_dir / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      schema: main\n"
        "      threads: 4\n"
        "      host: localhost\n"
        "      user: someone\n"
        "      dbname: shopdb\n"
        "      password: pw\n",
    )
    return profiles_dir


def _error_text(exc):
    parts = [str(exc)]
    msg = getattr(exc, "message", None)
    if msg is not None:
        parts.append(str(msg))
    return " ".join(parts)


def test_ac_cfg_003_render_text_context(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)
    monkeypatch.delenv("VAR-DMT-TARGET", raising=False)
    monkeypatch.delenv("VAR-DMT-PROFILES-DIR", raising=False)

    project_dir = _make_project(tmp_path)
    project = project_config.load_project(str(project_dir), cli_vars={"region": "us"})
    assert field(project, "vars") == {"region": "eu"}
    assert field(project, "cli_vars") == {"region": "us"}

    # First: env_var + var with cli_vars precedence + var default
    first = project_config.render_text(
        '{{ env_var("SHOP_SCHEMA") }}-{{ var("region") }}-{{ var("tier", "gold") }}',
        project=project,
    )
    assert first == "analytics-us-gold"

    # Second: unset environment variable without default
    with pytest.raises(project_config.ConfigError) as exc_info:
        project_config.render_text(
            '{{ env_var("DOES_NOT_EXIST") }}',
            project=project,
        )
    assert "DOES_NOT_EXIST" in _error_text(exc_info.value)

    # Third: undefined var without default
    with pytest.raises(project_config.ConfigError) as exc_info:
        project_config.render_text(
            '{{ var("nope") }}',
            project=project,
        )
    assert "nope" in _error_text(exc_info.value)

    # Fourth: secret credential key is not exposed on target
    profiles_dir = _make_profiles(tmp_path)
    target = project_config.load_target(
        project,
        profiles_dir=str(profiles_dir),
        target="dev",
    )
    assert field(target, "credentials")["password"] == "pw"

    with pytest.raises(project_config.ConfigError):
        project_config.render_text(
            "{{ target.password }}",
            project=project,
            target=target,
        )