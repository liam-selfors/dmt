# hotdocs-criterion: sha256:0620c02946c4f5bf832fbfbd2efadcc68c980b52ee05c9f2c89bc8e8c7a8d897
"""AC-CLI-003: a component that cannot be loaded makes main print
"dmt: cannot load <slug>: <reason>" to stderr and return 3."""

import dmt_cli


def test_ac_cli_003_missing_docs_task_returns_3(tmp_path, monkeypatch, capsys):
    # A tool root that has a gen directory but no gen/docs-task.
    tool_root = tmp_path / "tool"
    (tool_root / "gen").mkdir(parents=True)

    # Run from a fresh, empty working directory so that no repo-root copy
    # of gen/docs-task can be found either.
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)

    rc = dmt_cli.main(["docs", "generate"], tool_root=str(tool_root))

    captured = capsys.readouterr()
    assert rc == 3
    assert "dmt: cannot load docs-task" in captured.err