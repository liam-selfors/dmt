# hotdocs-criterion: sha256:5a0f38a671e6ba87a0ebfc7c6cbb39788e349b35aff05e8d51321415c0318628
import os

import pytest

import deploy_task


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project / "models").mkdir()
    db_path = str(tmp_path / "shop.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    return str(project)


def _run(argv):
    try:
        return deploy_task.main(argv)
    except SystemExit as exc:  # main must never let an exception escape
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))


def test_ac_dtask_001_argument_parsing_exit_codes(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = _make_project(tmp_path)
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    monkeypatch.chdir(str(workdir))

    rc1 = _run(["plan", "--project-dir", project_dir, "--offline"])
    out1 = capsys.readouterr()
    assert rc1 == 0, "stderr: " + out1.err

    rc2 = _run(["plan", "--project-dir=" + project_dir, "--offline"])
    out2 = capsys.readouterr()
    assert rc2 == 0, "stderr: " + out2.err

    rc3 = _run(["plan", "--target"])
    capsys.readouterr()
    assert rc3 == 3

    rc4 = _run(["plan", "--nope"])
    capsys.readouterr()
    assert rc4 == 3

    rc5 = _run(["launch"])
    capsys.readouterr()
    assert rc5 == 3

    rc6 = _run(["test", "--project-dir", project_dir, "--sample-size", "0"])
    capsys.readouterr()
    assert rc6 == 3