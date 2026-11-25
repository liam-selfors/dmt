# hotdocs-criterion: sha256:6e6a98c1818b9b56fc79eec9ac7aea1386ee769228321fd2f502a8e5c6735910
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
def test_ac_init_001_usage_errors_return_3(argv, tmp_path, monkeypatch, capsys):
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)

    rc = dmt_init.main(list(argv))

    captured = capsys.readouterr()
    assert rc == 3, "expected exit code 3 for " + repr(argv) + ", got " + repr(rc)
    assert "usage" in captured.err.lower(), (
        "expected usage on stderr for " + repr(argv) + ", got stderr " + repr(captured.err)
    )