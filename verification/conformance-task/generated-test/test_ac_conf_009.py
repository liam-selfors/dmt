# hotdocs-criterion: sha256:972101b880ba1ef4d304c314122d401717e504328ad7fcb74de972f75d7cc958
import re

import pytest

import conformance_task


PROJECT_DIR_HELP = "Directory holding dmt_project.yml (default: the current directory)"
KEEP_HELP = "Keep the scratch schema after the run"


def _squash(text):
    return re.sub(r"\s+", " ", text)


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_ac_conf_009_help_prints_documented_texts(flag, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.chdir(tmp_path)

    rc = conformance_task.main(["conformance", flag])

    out = capsys.readouterr().out
    assert rc == 0, "main returned " + repr(rc) + " for " + repr(flag)
    assert rc != 3
    squashed = _squash(out)
    assert _squash(PROJECT_DIR_HELP) in squashed, squashed
    assert _squash(KEEP_HELP) in squashed, squashed