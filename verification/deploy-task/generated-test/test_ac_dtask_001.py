# hotdocs-criterion: sha256:165579443a7cdb6175cf856dac5385f3ffcaae45d71e86405a03daa246533f2a
"""AC-DTASK-001: argument parsing of deploy_task.main (R-DTASK-001).

Given a minimal project "shop" with a duckdb profile (path to a temp file
database) and one model file models/t.yml holding the entity t, main returns
0 for the two plan --offline forms (``--flag value`` and ``--flag=value``)
and 3 for a value flag without a value, an unknown flag, an unknown verb and
a non-positive --sample-size.
"""

import json

import pytest

import deploy_task


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def project_dir(tmp_path, monkeypatch):
    for var in ("DMT_PROFILES_DIR", "DMT_TARGET"):
        monkeypatch.delenv(var, raising=False)

    proj = tmp_path / "shop"
    proj.mkdir()

    # Minimal project: exactly the two lines.
    _write(proj / "dmt_project.yml", "name: shop\nconfig-version: 1\n")

    db_path = str(tmp_path / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    _write(proj / "profiles.yml", profiles)

    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: t\n"
        "    schema: main\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "    primary_key: [id]\n"
    )
    _write(proj / "models" / "t.yml", model)

    monkeypatch.chdir(proj)
    return str(proj)


def _argv_cases():
    return [
        ("plan_space_form", lambda d: ["plan", "--project-dir", d, "--offline"], 0),
        ("plan_equals_form", lambda d: ["plan", "--project-dir=" + d, "--offline"], 0),
        ("value_flag_without_value", lambda d: ["plan", "--target"], 3),
        ("unknown_flag", lambda d: ["plan", "--nope"], 3),
        ("unknown_verb", lambda d: ["launch"], 3),
        (
            "sample_size_zero",
            lambda d: ["test", "--project-dir", d, "--sample-size", "0"],
            3,
        ),
    ]


@pytest.mark.parametrize(
    "build_argv,expected",
    [(c[1], c[2]) for c in _argv_cases()],
    ids=[c[0] for c in _argv_cases()],
)
def test_main_argument_parsing_exit_codes(project_dir, build_argv, expected, capsys):
    argv = build_argv(project_dir)
    try:
        code = deploy_task.main(argv)
    except SystemExit as exc:  # main must never let SystemExit escape
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))
    captured = capsys.readouterr()
    assert code == expected, (
        "argv=" + repr(argv) + " returned " + repr(code)
        + "; stderr=" + repr(captured.err) + "; stdout=" + repr(captured.out)
    )