# hotdocs-criterion: sha256:d01d371fd8770806d0e73da01e509e1681241f7a210fc74dabea71e8cbe75c1c
"""AC-INIT-004: init into a directory that already holds README.md skips it.

Given a directory that already holds README.md
When main(["init", "shop", "--dir", dir]) runs
Then it returns 0, prints "Skipped README.md (exists)" and
"Created dmt_project.yml", and README.md is unchanged.
"""

import dmt_init


def test_ac_init_004_existing_readme_is_skipped(tmp_path, monkeypatch, capsys):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)

    project_dir = tmp_path / "shop_project"
    project_dir.mkdir()
    readme = project_dir / "README.md"
    original = b"# My own README\n\nHand-written content that must survive.\n"
    readme.write_bytes(original)

    rc = dmt_init.main(["init", "shop", "--dir", str(project_dir)])

    captured = capsys.readouterr()
    out = captured.out

    assert rc == 0, "expected exit code 0, got %r; stdout=%r stderr=%r" % (
        rc,
        out,
        captured.err,
    )
    assert "Skipped README.md (exists)" in out, out
    assert "Created dmt_project.yml" in out, out

    # README.md is byte-for-byte unchanged.
    assert readme.read_bytes() == original

    # The project file the output claims was created actually exists.
    assert (project_dir / "dmt_project.yml").is_file()

    # README.md was skipped, never reported as created.
    for line in out.splitlines():
        stripped = line.strip()
        if stripped.startswith("Created"):
            assert not stripped.endswith("README.md"), out