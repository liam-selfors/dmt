# hotdocs-criterion: sha256:2c48e8af726b0e827ed5a7ebd9b5632b35a904f33df9737afde943a65351b9e6
import pytest

import dmt_init


CASES = [
    ["init"],
    ["init", "9bad"],
    ["init", "shop", "--adapter", "mysql"],
    ["init", "shop", "--colour"],
    ["init", "shop", "--dir"],
]


@pytest.mark.parametrize(
    "argv",
    CASES,
    ids=["missing-name", "invalid-name", "unknown-adapter", "unknown-flag", "dir-without-value"],
)
def test_ac_init_001_usage_errors_return_3_with_usage_on_stderr(argv, tmp_path, monkeypatch, capsys):
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    assert list(workdir.iterdir()) == []

    rc = dmt_init.main(list(argv))

    captured = capsys.readouterr()
    assert rc == 3
    assert "usage" in captured.err.lower()