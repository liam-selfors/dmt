# hotdocs-criterion: sha256:764884eef265e993c24e39793ddcf9231958c82d91ad0c8eed9ecd51b578db94
import os

import pytest

import dmt_init


CASES = [
    ["init"],
    ["init", "9bad"],
    ["init", "shop", "--adapter", "mysql"],
    ["init", "shop", "--colour"],
    ["init", "shop", "--dir"],
]


@pytest.mark.parametrize("argv", CASES, ids=[" ".join(a) for a in CASES])
def test_ac_init_001_usage_errors_return_3_with_usage_on_stderr(argv, tmp_path, monkeypatch, capsys):
    workdir = tmp_path / "work"
    workdir.mkdir()
    assert os.listdir(str(workdir)) == []
    monkeypatch.chdir(str(workdir))

    capsys.readouterr()
    rc = dmt_init.main(list(argv))
    captured = capsys.readouterr()

    assert rc == 3, "expected exit code 3 for argv " + repr(argv) + ", got " + repr(rc)
    err = captured.err
    assert err.strip() != "", "expected usage on stderr for argv " + repr(argv)
    lowered = err.lower()
    assert "init" in lowered, "stderr does not look like usage for argv " + repr(argv) + ": " + repr(err)
    assert "usage" in lowered or "name" in lowered, (
        "stderr does not look like usage for argv " + repr(argv) + ": " + repr(err)
    )