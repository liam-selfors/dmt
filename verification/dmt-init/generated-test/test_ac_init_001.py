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


@pytest.mark.parametrize("argv", CASES, ids=[" ".join(c) for c in CASES])
def test_usage_errors_return_3_with_usage_on_stderr(argv, tmp_path, monkeypatch, capsys):
    work = tmp_path / "work"
    work.mkdir()
    assert os.listdir(str(work)) == []
    monkeypatch.chdir(str(work))

    rc = dmt_init.main(list(argv), repo_root=str(tmp_path))

    captured = capsys.readouterr()
    assert rc == 3, "argv=%r returned %r" % (argv, rc)
    err = captured.err
    assert err.strip(), "argv=%r printed nothing on stderr" % (argv,)
    lowered = err.lower()
    assert "usage" in lowered or "dmt init" in lowered, (
        "argv=%r stderr does not look like usage: %r" % (argv, err)
    )