# hotdocs-criterion: sha256:93352affd636461a0cfa953e4d7879a892fb66adaed4100207441f358cf82123
import pytest

import conformance_task


def _make_project(root):
    project = root / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(project / "dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      schema: main\n"
        + "      path: " + repr(db_path) + "\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    return project


CASES = [
    ("keep_with_value", lambda d: ["conformance", "--project-dir", d, "--keep=x"]),
    ("unknown_flag", lambda d: ["conformance", "--bogus"]),
    ("abbreviated_flag", lambda d: ["conformance", "--project-dir", d, "--kee"]),
    ("missing_verb", lambda d: ["--project-dir", d]),
    ("wrong_verb", lambda d: ["plan", "--project-dir", d]),
    ("empty_argv", lambda d: []),
]


@pytest.mark.parametrize("label,build", CASES, ids=[c[0] for c in CASES])
def test_usage_errors_return_3_and_print_usage(label, build, tmp_path, monkeypatch, capsys):
    project = _make_project(tmp_path)
    monkeypatch.chdir(project)
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project))
    argv = build(str(project))

    capsys.readouterr()
    try:
        rc = conformance_task.main(argv)
    except SystemExit as exc:  # main must return, not exit
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))

    captured = capsys.readouterr()
    assert rc == 3, "expected exit code 3 for " + repr(argv) + ", got " + repr(rc)
    assert "usage" in captured.err.lower(), (
        "expected a usage message on stderr for " + repr(argv) + ", got " + repr(captured.err)
    )