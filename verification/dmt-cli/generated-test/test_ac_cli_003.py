# hotdocs-criterion: sha256:2ba9fb09260c92b82074724c1f4921de465eab59d965d6c1957ec637f5f5fe5a
import os
from pathlib import Path

import dmt_cli


def test_ac_cli_003_missing_component_reports_cannot_load(tmp_path, capsys, monkeypatch):
    root = tmp_path.resolve() / "toolroot"
    (root / "gen").mkdir(parents=True)
    assert not (root / "gen" / "docs-task").exists()

    # Keep any working-directory-based lookup away from the real repository.
    monkeypatch.chdir(root)

    result = dmt_cli.main(["docs", "generate"], tool_root=str(root))

    captured = capsys.readouterr()
    assert result == 3

    prefix = "dmt: cannot load docs-task: no module docs_task in "
    assert prefix in captured.err

    candidates = {
        str(root / "gen" / "docs-task"),
        os.path.join(str(root), "gen", "docs-task"),
        str(root) + "/gen/docs-task",
    }
    assert any(prefix + c in captured.err for c in candidates), captured.err

    # The reported path must be the path itself, not a longer path beginning with it.
    idx = captured.err.index(prefix) + len(prefix)
    rest = captured.err[idx:]
    matched = [c for c in candidates if rest.startswith(c)]
    assert matched, captured.err
    tail = rest[len(max(matched, key=len)):]
    assert tail == "" or not (tail[0].isalnum() or tail[0] in "_-/\\"), captured.err