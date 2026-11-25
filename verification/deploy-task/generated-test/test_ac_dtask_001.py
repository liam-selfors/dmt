# hotdocs-criterion: sha256:1b3227caf9f4d06d2b932982dd9a48d6be37267b31bc75311e1ade934d4e54b3
"""AC-DTASK-001: deploy-task `main` argument parsing and usage exit codes (R-DTASK-001)."""

import os

import pytest

import deploy_task


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


@pytest.fixture
def project(tmp_path, monkeypatch):
    proj = tmp_path / "shop"
    proj.mkdir()
    (proj / "models").mkdir()
    _write(str(proj / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")

    db_path = str(tmp_path / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    _write(str(proj / "profiles.yml"), profiles)

    monkeypatch.setenv("DMT_PROFILES_DIR", str(proj))
    monkeypatch.chdir(str(proj))
    return str(proj)


def _run(argv):
    try:
        return deploy_task.main(list(argv))
    except SystemExit as exc:  # main must return, never exit
        pytest.fail("main(" + repr(argv) + ") raised SystemExit(" + repr(exc.code) + ") instead of returning")


def test_ac_dtask_001_argument_forms_and_usage_errors(project):
    d = project

    ok_cases = [
        ["plan", "--project-dir", d, "--offline"],
        ["plan", "--project-dir=" + d, "--offline"],
    ]
    for argv in ok_cases:
        rc = _run(argv)
        assert rc == 0, "expected 0 for " + repr(argv) + ", got " + repr(rc)

    usage_cases = [
        ["plan", "--target"],
        ["plan", "--nope"],
        ["launch"],
        ["test", "--project-dir", d, "--sample-size", "0"],
    ]
    for argv in usage_cases:
        rc = _run(argv)
        assert rc == 3, "expected 3 for " + repr(argv) + ", got " + repr(rc)