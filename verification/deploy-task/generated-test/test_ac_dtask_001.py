# hotdocs-criterion: sha256:8140489773f6a880407f1f0305deba8a12e3048e66111a7ea3c5caa1103a6084
import os

import pytest

import deploy_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


@pytest.fixture
def project(tmp_path, monkeypatch):
    proj = tmp_path / "shop"
    proj.mkdir()
    _write(str(proj / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    (proj / "models").mkdir()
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
    except SystemExit as exc:  # pragma: no cover - reported as a failure below
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))


def test_ac_dtask_001_argument_parsing_exit_codes(project):
    d = project
    cases = [
        (["plan", "--project-dir", d, "--offline"], 0),
        (["plan", "--project-dir=" + d, "--offline"], 0),
        (["plan", "--target"], 3),
        (["plan", "--nope"], 3),
        (["launch"], 3),
        (["test", "--project-dir", d, "--sample-size", "0"], 3),
    ]
    got = []
    for argv, expected in cases:
        code = _run(argv)
        got.append((argv, code, expected))
    mismatches = [(a, c, e) for a, c, e in got if c != e]
    assert not mismatches, "unexpected exit codes (argv, got, expected): " + repr(mismatches)