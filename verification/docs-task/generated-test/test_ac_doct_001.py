# hotdocs-criterion: sha256:2d85eb38cf261659f2a0fb76dfc5566b5eb588a6dd2e96a0a4320914965af135
import pytest

import docs_task


def _make_project(root):
    project = root / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (project / "profiles.yml").write_text(
        "shop:\n"
        + "  target: " + repr("dev") + "\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: " + repr("duckdb") + "\n"
        + "      path: " + repr("dev.duckdb") + "\n"
        + "      schema: " + repr("main") + "\n",
        encoding="utf-8",
    )
    return str(project)


def _cases(d):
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


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    return _make_project(tmp_path)


@pytest.mark.parametrize("index", list(range(13)))
def test_ac_doct_001_usage_and_config_errors_return_3(env, capsys, index):
    argv = _cases(env)[index]
    try:
        rc = docs_task.main(list(argv))
    except SystemExit as exc:  # no exception may escape main
        pytest.fail("SystemExit escaped main for " + repr(argv) + ": " + repr(exc.code))
    captured = capsys.readouterr()
    assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc) + "; stderr: " + captured.err
    if index == 0:
        assert "nope" in captured.err