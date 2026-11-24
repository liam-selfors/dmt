# hotdocs-criterion: sha256:87bc61a86d1e16b6c439a7711be616bac607009e2290d1011fb6ccf915d4e321
import os
from pathlib import Path

import dmt_cli


def test_ac_cli_003_missing_component_reports_cannot_load(tmp_path, capsys):
    root = tmp_path / "toolroot"
    (root / "gen").mkdir(parents=True)
    assert not (root / "gen" / "docs-task").exists()

    rc = dmt_cli.main(["docs", "generate"], tool_root=str(root))

    captured = capsys.readouterr()
    assert rc == 3
    prefix = "dmt: cannot load docs-task: no module docs_task in "
    assert prefix in captured.err

    candidates = {
        str(root / "gen" / "docs-task"),
        os.path.join(str(root), "gen", "docs-task"),
        str(Path(os.path.realpath(str(root))) / "gen" / "docs-task"),
        str(root.resolve() / "gen" / "docs-task"),
    }
    after = captured.err.split(prefix, 1)[1]
    first_line = after.splitlines()[0] if after.splitlines() else after
    stripped = first_line.strip().rstrip("/").rstrip(os.sep)
    assert any(
        stripped == c or stripped == c.rstrip("/") for c in candidates
    ), "unexpected path in stderr: " + repr(first_line) + " expected one of " + repr(sorted(candidates))