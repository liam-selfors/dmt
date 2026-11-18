# hotdocs-criterion: sha256:940b539bef3385fd31d4bdc6eca4f89eb9f308014bc85ca4acaaa6523bd12604
import pytest

import dmt_init


CASES = [
    ["init"],
    ["init", "9bad"],
    ["init", "shop", "--adapter", "mysql"],
    ["init", "shop", "--colour"],
    ["init", "shop", "--dir"],
]


@pytest.mark.parametrize("argv", CASES, ids=lambda a: " ".join(a))
def test_ac_init_001_usage_errors_return_3(argv, tmp_path, monkeypatch, capsys):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    assert list(work.iterdir()) == []

    capsys.readouterr()
    rc = dmt_init.main(list(argv))
    captured = capsys.readouterr()

    assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc)
    err = captured.err
    assert err.strip() != "", "no usage on stderr for " + repr(argv)
    lowered = err.lower()
    assert "usage" in lowered or "dmt init" in lowered, (
        "stderr does not look like usage for " + repr(argv) + ": " + repr(err)
    )


def test_ac_init_001_all_cases_in_one_directory(tmp_path, monkeypatch, capsys):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)

    for argv in CASES:
        capsys.readouterr()
        rc = dmt_init.main(list(argv))
        captured = capsys.readouterr()
        assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc)
        assert captured.err.strip() != "", "no usage on stderr for " + repr(argv)