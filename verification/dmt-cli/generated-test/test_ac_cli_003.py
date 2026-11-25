# hotdocs-criterion: sha256:29f92456c89873ee3f43bc3de48187d7882444ccf7e97ac9441a51b46dc9dfd1
import os
from pathlib import Path

import dmt_cli


def test_ac_cli_003_missing_component_reports_cannot_load(tmp_path, monkeypatch, capsys):
    root = (tmp_path / "toolroot").resolve()
    (root / "gen").mkdir(parents=True)
    # Ensure gen/docs-task does not exist under the tool root.
    assert not (root / "gen" / "docs-task").exists()

    # Run from an empty working directory so no other repo root supplies docs-task.
    workdir = (tmp_path / "work").resolve()
    workdir.mkdir()
    monkeypatch.chdir(workdir)

    rc = dmt_cli.main(["docs", "generate"], tool_root=str(root))

    captured = capsys.readouterr()
    assert rc == 3, "expected exit code 3, got " + repr(rc) + "; stderr=" + repr(captured.err)

    prefix = "dmt: cannot load docs-task: no module docs_task in "
    expected_paths = {
        str(root / "gen" / "docs-task"),
        os.path.join(str(root), "gen", "docs-task"),
        str(root) + "/gen/docs-task",
    }
    assert any(prefix + p in captured.err for p in expected_paths), (
        "stderr did not contain expected message; stderr=" + repr(captured.err)
    )