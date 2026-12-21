# hotdocs-criterion: sha256:75e2be3a77f1dc1566d18365dbf7a73bf338e72536edbb88ebb76793c4a1a2ce
import os

import pytest

import conformance_task


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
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
    (project / "profiles.yml").write_text(profiles)
    return str(project)


@pytest.mark.parametrize(
    "case",
    [
        "keep_with_value",
        "bogus_flag",
        "abbreviated_keep",
        "missing_verb",
        "wrong_verb",
        "empty",
    ],
)
def test_usage_errors_return_3_and_print_usage(tmp_path, monkeypatch, capsys, case):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = _make_project(tmp_path)
    monkeypatch.chdir(str(tmp_path))

    argvs = {
        "keep_with_value": ["conformance", "--project-dir", project_dir, "--keep=x"],
        "bogus_flag": ["conformance", "--bogus"],
        "abbreviated_keep": ["conformance", "--project-dir", project_dir, "--kee"],
        "missing_verb": ["--project-dir", project_dir],
        "wrong_verb": ["plan", "--project-dir", project_dir],
        "empty": [],
    }
    argv = argvs[case]

    capsys.readouterr()
    try:
        rc = conformance_task.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - main must return, not exit
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") instead of returning 3")
    captured = capsys.readouterr()

    assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc)
    assert "usage" in captured.err.lower(), (
        "argv " + repr(argv) + " printed no usage to stderr: " + repr(captured.err)
    )