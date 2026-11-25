# hotdocs-criterion: sha256:0c000e1be011423e80c4727006b5c090cde93e032cdf01ffd0e5452f9b230f48
import dataclasses
import sys

import conformance_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_project(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    profiles_dir = tmp_path / "profiles"
    profiles_dir.mkdir()
    db_path = str(tmp_path / "dev.duckdb")
    text = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (profiles_dir / "profiles.yml").write_text(text)
    return str(project_dir), str(profiles_dir)


def _argv(project_dir, profiles_dir):
    return [
        "conformance",
        "--project-dir",
        project_dir,
        "--profiles-dir",
        profiles_dir,
    ]


def _output(capsys):
    captured = capsys.readouterr()
    return captured.out + captured.err


def test_deploy_failure_reports_reason_and_skips(tmp_path, monkeypatch, capsys):
    project_dir, profiles_dir = _make_project(tmp_path)
    argv = _argv(project_dir, profiles_dir)

    # First run loads the dependency modules into sys.modules.
    conformance_task.main(list(argv))
    _output(capsys)

    assert "deploy_executor" in sys.modules
    deploy_executor = sys.modules["deploy_executor"]
    real_apply = deploy_executor.apply

    def apply_with_step_error(*args, **kwargs):
        result = real_apply(*args, **kwargs)
        steps = list(field(result, "steps"))
        assert steps, "real apply returned no steps"
        steps[0] = dataclasses.replace(steps[0], status="error", message="boom")
        return dataclasses.replace(result, status="error", steps=steps)

    monkeypatch.setattr(deploy_executor, "apply", apply_with_step_error)

    rc = conformance_task.main(list(argv))
    out = _output(capsys)

    assert rc == 1, out
    for expected in [
        "FAIL deploy: boom",
        "SKIP introspect",
        "SKIP idempotent",
        "SKIP valid_rows",
        "SKIP orphan",
        "SKIP integrity_tests",
        "PASS cleanup",
        "Conformance: 1/7 checks passed on duckdb (dev)",
    ]:
        assert expected in out, (expected, out)

    def apply_with_status_error(*args, **kwargs):
        result = real_apply(*args, **kwargs)
        return dataclasses.replace(result, status="error")

    monkeypatch.setattr(deploy_executor, "apply", apply_with_status_error)

    rc2 = conformance_task.main(list(argv))
    out2 = _output(capsys)

    assert rc2 == 1, out2
    assert "FAIL deploy: apply status error" in out2, out2