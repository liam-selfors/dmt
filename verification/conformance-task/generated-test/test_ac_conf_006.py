# hotdocs-criterion: sha256:d210c2a8384af7d33a751c59807c4c71653f29814b56b2e76749c743198d9b7f
import dataclasses
import sys

import pytest

import conformance_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def replace(value, **changes):
    if isinstance(value, dict):
        new = dict(value)
        new.update(changes)
        return new
    return dataclasses.replace(value, **changes)


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(tmp_path / "conformance.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles)
    return str(project)


def _lines(captured):
    text = captured.out + "\n" + captured.err
    return [line.strip() for line in text.splitlines()]


def test_ac_conf_006_deploy_failure_skips_remaining_checks(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = _make_project(tmp_path)

    # First run: loads the dependency modules into sys.modules.
    conformance_task.main(["conformance", "--project-dir", project_dir])
    capsys.readouterr()

    assert "deploy_executor" in sys.modules
    deploy_executor = sys.modules["deploy_executor"]
    real_apply = deploy_executor.apply

    # Variant 1: first step errors with message "boom".
    def apply_with_step_error(*args, **kwargs):
        result = real_apply(*args, **kwargs)
        steps = list(field(result, "steps"))
        assert steps, "real apply returned no steps"
        steps[0] = replace(steps[0], status="error", message="boom")
        return replace(result, status="error", steps=steps)

    monkeypatch.setattr(deploy_executor, "apply", apply_with_step_error)
    rc = conformance_task.main(["conformance", "--project-dir", project_dir])
    lines = _lines(capsys.readouterr())

    assert rc == 1
    expected = [
        "FAIL deploy: boom",
        "SKIP introspect",
        "SKIP idempotent",
        "SKIP valid_rows",
        "SKIP orphan",
        "SKIP integrity_tests",
        "PASS cleanup",
        "Conformance: 1/7 checks passed on duckdb (dev)",
    ]
    for item in expected:
        assert any(item in line for line in lines), (item, lines)

    # Variant 2: result status error, every step left "success".
    def apply_with_status_error(*args, **kwargs):
        result = real_apply(*args, **kwargs)
        return replace(result, status="error")

    monkeypatch.setattr(deploy_executor, "apply", apply_with_status_error)
    conformance_task.main(["conformance", "--project-dir", project_dir])
    lines = _lines(capsys.readouterr())

    assert any("FAIL deploy: apply status error" in line for line in lines), lines