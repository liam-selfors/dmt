import dmt_cli


def test_missing_docs_task_component_returns_3_and_reports_cannot_load(tmp_path, monkeypatch, capsys):
    # A tool root that has a gen/ directory but no gen/docs-task.
    root = tmp_path / "toolroot"
    (root / "gen").mkdir(parents=True)
    assert not (root / "gen" / "docs-task").exists()

    # Run from a directory with no gen/docs-task either, so no repo-root
    # copy of the component can be found.
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)

    rc = dmt_cli.main(["docs", "generate"], tool_root=str(root))
    captured = capsys.readouterr()

    assert rc == 3
    assert "dmt: cannot load docs-task" in captured.err