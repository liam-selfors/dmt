# hotdocs-criterion: sha256:25ccef04dc5db4851e0e3a334606330af73fb51ffabee9b0b28fac1931a37ba4
"""AC-CONF-001: a wrong verb, a missing verb, an unknown flag, an
abbreviated flag or a value given to a boolean flag prints usage to
stderr and returns 3."""

import os

import pytest

import conformance_task


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(tmp_path / "dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    return str(project)


CASES = [
    ("keep_with_value", lambda d: ["conformance", "--project-dir", d, "--keep=x"]),
    ("unknown_flag", lambda d: ["conformance", "--bogus"]),
    ("abbreviated_flag", lambda d: ["conformance", "--project-dir", d, "--kee"]),
    ("missing_verb_with_flags", lambda d: ["--project-dir", d]),
    ("other_verb", lambda d: ["plan", "--project-dir", d]),
    ("empty_argv", lambda d: []),
]


@pytest.mark.parametrize("name,build", CASES, ids=[c[0] for c in CASES])
def test_usage_errors_return_3_and_print_usage(name, build, tmp_path, monkeypatch, capsys):
    project_dir = _make_project(tmp_path)
    monkeypatch.chdir(project_dir)
    monkeypatch.setenv("DMT_PROFILES_DIR", project_dir)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    argv = build(project_dir)
    capsys.readouterr()
    rc = conformance_task.main(argv)
    captured = capsys.readouterr()

    assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc) + "; stderr: " + captured.err
    assert captured.err.strip() != "", "argv " + repr(argv) + " printed nothing to stderr"
    assert "usage" in captured.err.lower(), (
        "argv " + repr(argv) + " did not print a usage message to stderr: " + repr(captured.err)
    )
    # A usage error never touches the warehouse: no database file was created.
    assert not os.path.exists(str(tmp_path / "dev.duckdb"))