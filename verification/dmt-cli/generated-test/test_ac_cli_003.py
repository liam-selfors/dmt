# hotdocs-criterion: sha256:4cc5aa23e57bfbdda8f1435b8dc5ac4defba8815f8614a3aea1b47ca69a081b3
import os
from pathlib import Path

import dmt_cli


def _candidate_paths(root):
    root_str = str(root)
    candidates = {
        os.path.join(root_str, "gen", "docs-task"),
        str(Path(root_str) / "gen" / "docs-task"),
    }
    resolved = str(Path(root_str).resolve())
    candidates.add(os.path.join(resolved, "gen", "docs-task"))
    candidates.add(str(Path(resolved) / "gen" / "docs-task"))
    return candidates


def test_ac_cli_003_missing_component_returns_3_with_reason(tmp_path, monkeypatch, capsys):
    root = tmp_path / "toolroot"
    (root / "gen").mkdir(parents=True)
    assert not (root / "gen" / "docs-task").exists()

    # Run from a working directory with no gen/ so no repo-level copy is found.
    cwd = tmp_path / "work"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    rc = dmt_cli.main(["docs", "generate"], tool_root=str(root))
    captured = capsys.readouterr()

    assert rc == 3
    prefix = "dmt: cannot load docs-task: no module docs_task in "
    assert prefix in captured.err, captured.err
    assert any(prefix + p in captured.err for p in _candidate_paths(root)), captured.err