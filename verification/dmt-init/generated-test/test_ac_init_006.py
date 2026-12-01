# hotdocs-criterion: sha256:29ad74f0a020598db1abd2ff89944d5effd29210ffa79ff0f47235f96a2f41a0
import os

import pytest

import dmt_init


HELP_TEXTS = [
    "Name of the new project",
    "Warehouse adapter of the dev target (default: duckdb)",
    "Directory to create (default: ./NAME)",
]


def _normalize(text):
    return " ".join(text.split())


def _all_files(root):
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames:
            found.append(os.path.join(dirpath, name))
        for name in filenames:
            found.append(os.path.join(dirpath, name))
    return sorted(found)


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_ac_init_006_help_prints_help_text_and_returns_zero(flag, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "200")
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)

    before = _all_files(str(workdir))
    capsys.readouterr()

    try:
        rc = dmt_init.main(["init", flag])
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(flag))

    captured = capsys.readouterr()

    assert rc == 0, "expected 0 for " + repr(flag) + ", got " + repr(rc)
    assert rc != 3

    after = _all_files(str(workdir))
    assert after == before, "files were written: " + repr(after)

    out = _normalize(captured.out)
    for text in HELP_TEXTS:
        assert _normalize(text) in out, (
            "help text " + repr(text) + " missing from stdout for " + repr(flag) + ": " + repr(out)
        )