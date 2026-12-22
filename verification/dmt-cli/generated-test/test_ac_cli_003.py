# hotdocs-criterion: sha256:1cfddf5fa434706684b2428cfddbabc15d13148b87ac1c995bfd789c5f0e2cd2
import os
from pathlib import Path

import dmt_cli


PREFIX = "dmt: cannot load docs-task: no module docs_task in "


def _candidate_paths(root):
    raw = str(root)
    resolved = str(Path(root).resolve())
    candidates = []
    for base in (raw, resolved):
        for sep_path in (
            os.path.join(base, "gen", "docs-task"),
            base + "/gen/docs-task",
        ):
            if sep_path not in candidates:
                candidates.append(sep_path)
    return candidates


def test_ac_cli_003_missing_component_reports_and_returns_3(tmp_path, monkeypatch, capsys):
    root = tmp_path / "toolroot"
    root.mkdir()
    (root / "gen").mkdir()
    assert not (root / "gen" / "docs-task").exists()

    # Run from an empty directory so no repo_root copy of docs-task can be found.
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)

    rc = dmt_cli.main(["docs", "generate"], tool_root=str(root))

    captured = capsys.readouterr()
    assert rc == 3, "expected exit code 3, got " + repr(rc) + "; stderr=" + repr(captured.err)

    err = captured.err
    assert PREFIX in err, "stderr missing prefix: " + repr(err)

    after = err[err.index(PREFIX) + len(PREFIX):]
    matched = any(after.startswith(candidate) for candidate in _candidate_paths(root))
    assert matched, (
        "stderr path does not match root/gen/docs-task: "
        + repr(after)
        + " expected one of "
        + repr(_candidate_paths(root))
    )