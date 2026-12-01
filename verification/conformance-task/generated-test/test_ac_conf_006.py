# hotdocs-criterion: sha256:cbec25dfc5f28b6c99782af02dd72a6736e09c62c996f79c42ac9ce6780c296c
import dataclasses
import sys

import conformance_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def _assert_in_order(text, items):
    pos = -1
    for item in items:
        idx = text.find(item, pos + 1)
        assert idx != -1, "missing or out of order: " + repr(item) + "\n" + text
        pos = idx


def test_ac_conf_006_deploy_failure_reasons_and_skips(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)
    project_dir = _make_project(tmp_path)

    # First run loads the dependency modules into sys.modules.
    conformance_task.main(["conformance", "--project-dir", project_dir])
    capsys.readouterr()

    deploy_executor = sys.modules["deploy_executor"]
    real_apply = deploy_executor.apply

    def apply_with_step_error(*args, **kwargs):
        result = real_apply(*args, **kwargs)
        steps = list(field(result, "steps"))
        assert steps, "real apply returned no steps"
        steps[0] = dataclasses.replace(steps[0], status="error", message="boom")
        return dataclasses.replace(result, status="error", steps=steps)

    monkeypatch.setattr(deploy_executor, "apply", apply_with_step_error)
    rc = conformance_task.main(["conformance", "--project-dir", project_dir])
    captured = capsys.readouterr()
    out = captured.out + captured.err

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
    for line in expected:
        assert line in out, "missing " + repr(line) + " in output:\n" + out
    _assert_in_order(out, expected)

    def apply_with_status_error(*args, **kwargs):
        result = real_apply(*args, **kwargs)
        return dataclasses.replace(result, status="error")

    monkeypatch.setattr(deploy_executor, "apply", apply_with_status_error)
    conformance_task.main(["conformance", "--project-dir", project_dir])
    captured = capsys.readouterr()
    out2 = captured.out + captured.err

    assert "FAIL deploy: apply status error" in out2, out2