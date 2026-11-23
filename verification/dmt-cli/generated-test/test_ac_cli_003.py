# hotdocs-criterion: sha256:7df0553890ce6c5e18e69c167f7121d35428562d6cbb3d823f3f2cbe8cb8ed49
import dmt_cli


def test_ac_cli_003_missing_component_returns_3_and_reports_cannot_load(tmp_path, monkeypatch, capsys):
    # A tool root that has a gen directory but no gen/docs-task.
    root = tmp_path / "tool"
    (root / "gen").mkdir(parents=True)
    assert not (root / "gen" / "docs-task").exists()

    # Run from an empty working directory so no repo-root copy of
    # gen/docs-task can be found either.
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)

    code = dmt_cli.main(["docs", "generate"], tool_root=str(root))

    captured = capsys.readouterr()
    assert code == 3
    assert "dmt: cannot load docs-task" in captured.err