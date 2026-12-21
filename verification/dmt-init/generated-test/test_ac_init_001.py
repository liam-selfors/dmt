# hotdocs-criterion: sha256:8cb6238c2441ef01d6c758d23ab8306c6dd575a494cdba511d628849a3a8cb1c
"""AC-INIT-001: usage errors of `dmt init` return 3 with usage on stderr."""

import pytest

import dmt_init


BAD_ARGVS = [
    ["init"],
    ["init", "9bad"],
    ["init", "shop", "--adapter", "mysql"],
    ["init", "shop", "--colour"],
    ["init", "shop", "--dir"],
]


@pytest.mark.parametrize(
    "argv",
    BAD_ARGVS,
    ids=["missing-name", "invalid-name", "unknown-adapter", "unknown-flag", "dir-without-value"],
)
def test_usage_errors_return_3_with_usage_on_stderr(argv, tmp_path, monkeypatch, capsys):
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    assert list(workdir.iterdir()) == []

    capsys.readouterr()
    rc = dmt_init.main(list(argv))
    captured = capsys.readouterr()

    assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc)
    assert "usage" in captured.err.lower(), (
        "argv " + repr(argv) + " did not print usage on stderr: " + repr(captured.err)
    )


def test_all_usage_errors_in_one_empty_directory(tmp_path, monkeypatch, capsys):
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)

    for argv in BAD_ARGVS:
        capsys.readouterr()
        rc = dmt_init.main(list(argv))
        captured = capsys.readouterr()
        assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc)
        assert "usage" in captured.err.lower(), (
            "argv " + repr(argv) + " did not print usage on stderr: " + repr(captured.err)
        )