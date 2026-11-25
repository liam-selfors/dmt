# hotdocs-criterion: sha256:2f67270d49be21de9765686e91be2676eed08467a420cd8ccccfbf944d2e1ddf
import os

import pytest

import docs_task


def write_project(base):
    project = base / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "models").mkdir()
    db_path = str(project / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
        "      threads: 1\n"
    )
    (project / "profiles.yml").write_text(profiles)
    return project


@pytest.fixture
def project(tmp_path, monkeypatch):
    p = write_project(tmp_path)
    monkeypatch.chdir(p)
    monkeypatch.setenv("DMT_PROFILES_DIR", str(p))
    return p


def argv_cases(d):
    return [
        ["docs", "generate", "--project-dir", d, "--target", "nope"],
        [],
        ["erd"],
        ["docs"],
        ["erd", "export", "--project-dir", d],
        ["erd", "export", "--project-dir", d, "--format", "mermaid", "-s", "colour:red"],
        ["docs", "publish"],
        ["erd", "export", "--project-dir", d, "--format", "png"],
        ["docs", "serve", "--project-dir", d, "--port", "x"],
        ["docs", "generate", "--project-dir", d, "--with-pl"],
        ["docs", "serve", "--project-dir", d, "--po", "1"],
        ["erd", "export", "--project-dir", d, "--form", "dot"],
        ["erd", "export", "--project-dir", d, "--format"],
    ]


def test_unknown_target_returns_3_and_names_it(project, capsys):
    d = str(project)
    rc = docs_task.main(["docs", "generate", "--project-dir", d, "--target", "nope"])
    captured = capsys.readouterr()
    assert rc == 3
    assert "nope" in captured.err


@pytest.mark.parametrize("index", list(range(13)))
def test_each_usage_or_config_error_returns_3(project, capsys, index):
    d = str(project)
    argv = argv_cases(d)[index]
    try:
        rc = docs_task.main(list(argv))
    except SystemExit as exc:  # main must return, not exit
        pytest.fail("main raised SystemExit(" + repr(exc.code) + ") for " + repr(argv))
    capsys.readouterr()
    assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc)