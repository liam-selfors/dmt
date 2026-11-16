import os

import pytest

import project_config


def _make_project(tmp_path, vars_, cli_vars):
    cls = getattr(project_config, "ProjectConfig", None)
    if cls is not None:
        return cls(
            name="shop",
            version="0.1.0",
            project_dir=str(tmp_path.resolve()),
            profile="shop",
            model_paths=["models"],
            target_path="target",
            packages_install_path="dmt_packages",
            vars=dict(vars_),
            cli_vars=dict(cli_vars),
            defaults={
                "schema": None,
                "enforcement": "auto",
                "strict_constraints": False,
                "audit_schema": None,
            },
            models={},
            lint={},
            quoting={"identifier": False},
            on_apply_start=[],
            on_apply_end=[],
        )
    proj_dir = tmp_path / "proj"
    proj_dir.mkdir()
    (proj_dir / "models").mkdir()
    (proj_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        "version: \"0.1.0\"\n"
        "profile: shop\n"
        "vars:\n"
        "  region: eu\n",
        encoding="utf-8",
    )
    return project_config.load_project(str(proj_dir), cli_vars=dict(cli_vars))


def _make_target():
    cls = getattr(project_config, "TargetConfig", None)
    assert cls is not None, "TargetConfig must be available from project_config"
    return cls(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="main",
        database="shopdb",
        threads=4,
        credentials={
            "host": "localhost",
            "user": "admin",
            "password": "pw",
            "dbname": "shopdb",
        },
    )


def test_ac_cfg_003_render_text_context(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOP_SCHEMA", "analytics")
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)

    project = _make_project(tmp_path, {"region": "eu"}, {"region": "us"})

    # First: env_var + var precedence (cli_vars over vars) + var default
    out = project_config.render_text(
        '{{ env_var("SHOP_SCHEMA") }}-{{ var("region") }}-{{ var("tier", "gold") }}',
        project=project,
    )
    assert out == "analytics-us-gold"

    # Second: unset env var with no default
    with pytest.raises(project_config.ConfigError) as ei:
        project_config.render_text(
            '{{ env_var("DOES_NOT_EXIST") }}', project=project
        )
    assert "DOES_NOT_EXIST" in str(ei.value)

    # Third: undefined var with no default
    with pytest.raises(project_config.ConfigError) as ei:
        project_config.render_text('{{ var("nope") }}', project=project)
    assert "nope" in str(ei.value)

    # Fourth: secret credential key is not exposed on target
    target = _make_target()
    with pytest.raises(project_config.ConfigError):
        project_config.render_text(
            "{{ target.password }}", project=project, target=target
        )