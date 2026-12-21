# hotdocs-criterion: sha256:44829c71de0a90954958f213efaf59d2af6d2396bf88ec178f8957b99ac182d6
import os
import re

import pytest

import dmt_init


HELP_TEXTS = [
    "Name of the new project",
    "Warehouse adapter of the dev target (default: duckdb)",
    "Directory to create (default: ./NAME)",
]


def _normalize(text):
    return re.sub(r"\s+", " ", text)


def _snapshot(root):
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        for d in dirnames:
            found.append(os.path.relpath(os.path.join(dirpath, d), root))
        for f in filenames:
            found.append(os.path.relpath(os.path.join(dirpath, f), root))
    return sorted(found)


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_init_help_prints_help_text_and_returns_zero(flag, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "200")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)

    before = _snapshot(str(tmp_path))
    capsys.readouterr()

    try:
        rc = dmt_init.main(["init", flag])
    except SystemExit as exc:  # pragma: no cover - failure path
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(flag))

    captured = capsys.readouterr()

    assert rc == 0
    assert rc != 3

    after = _snapshot(str(tmp_path))
    assert after == before, "files were written: " + repr(sorted(set(after) - set(before)))

    out = _normalize(captured.out)
    for text in HELP_TEXTS:
        assert text in out, repr(text) + " not found in stdout: " + repr(out)