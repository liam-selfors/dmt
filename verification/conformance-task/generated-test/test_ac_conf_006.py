# hotdocs-criterion: sha256:39b1117f9c9c3d3f8e3a283951b4ea92d6542d8d18eeb7d0a02f0ede1f313547
import dataclasses
import json
import sys
from pathlib import Path

import conformance_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_project(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(tmp_path / "conformance.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    return str(project_dir)


def _argv(project_dir):
    return [
        "conformance",
        "--project-dir",
        project_dir,
        "--profiles-dir",
        project_dir,
    ]


def _assert_in_order(out, expected):
    pos = -1
    for text in expected:
        idx = out.find(text, pos + 1)
        assert idx != -1, "missing or out of order: " + repr(text) + "\noutput:\n" + out
        pos = idx


def test_ac_conf_006_deploy_failure_reports_and_skips(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = _make_project(tmp_path)

    # First run so the dependency modules are loaded into sys.modules.
    conformance_task.main(_argv(project_dir))
    capsys.readouterr()

    assert "deploy_executor" in sys.modules
    deploy_executor = sys.modules["deploy_executor"]
    real_apply = deploy_executor.apply

    def apply_first_step_error(*args, **kwargs):
        result = real_apply(*args, **kwargs)
        steps = list(field(result, "steps"))
        assert steps, "real apply returned no steps"
        first = dataclasses.replace(steps[0], status="error", message="boom")
        return dataclasses.replace(result, status="error", steps=[first] + steps[1:])

    monkeypatch.setattr(deploy_executor, "apply", apply_first_step_error)
    rc = conformance_task.main(_argv(project_dir))
    out = capsys.readouterr().out

    assert rc == 1
    _assert_in_order(
        out,
        [
            "FAIL deploy: boom",
            "SKIP introspect",
            "SKIP idempotent",
            "SKIP valid_rows",
            "SKIP orphan",
            "SKIP integrity_tests",
            "PASS cleanup",
            "Conformance: 1/7 checks passed on duckdb (dev)",
        ],
    )

    def apply_status_error(*args, **kwargs):
        result = real_apply(*args, **kwargs)
        return dataclasses.replace(result, status="error")

    monkeypatch.setattr(deploy_executor, "apply", apply_status_error)
    rc2 = conformance_task.main(_argv(project_dir))
    out2 = capsys.readouterr().out

    assert rc2 == 1
    assert "FAIL deploy: apply status error" in out2