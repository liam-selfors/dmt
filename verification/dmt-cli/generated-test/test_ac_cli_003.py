# hotdocs-criterion: sha256:4cc5aa23e57bfbdda8f1435b8dc5ac4defba8815f8614a3aea1b47ca69a081b3
import os
from pathlib import Path

import dmt_cli


def test_ac_cli_003_missing_docs_task_reports_cannot_load(tmp_path, monkeypatch, capsys):
    # A tool root holding a gen directory but no gen/docs-task.
    root = tmp_path / "toolroot"
    (root / "gen").mkdir(parents=True)
    assert not (root / "gen" / "docs-task").exists()

    # Run from an empty working directory so no repo-level gen/docs-task
    # can be found either.
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)

    rc = dmt_cli.main(["docs", "generate"], tool_root=str(root))

    assert rc == 3

    captured = capsys.readouterr()
    stderr = captured.err

    prefix = "dmt: cannot load docs-task: no module docs_task in "
    assert prefix in stderr, stderr

    candidates = {
        str(root / "gen" / "docs-task"),
        os.path.join(str(root), "gen", "docs-task"),
        str(Path(os.path.realpath(str(root))) / "gen" / "docs-task"),
        str(root.resolve() / "gen" / "docs-task"),
    }
    assert any(prefix + c in stderr for c in candidates), (
        "expected one of " + repr(sorted(candidates)) + " after prefix in stderr: " + repr(stderr)
    )