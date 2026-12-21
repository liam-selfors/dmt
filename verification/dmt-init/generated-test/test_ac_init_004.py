# hotdocs-criterion: sha256:90c02ec019750ed659da6302b86e6f2db26d8a0492c945a1b8e0da8e8a18eb7b
"""AC-INIT-004: init into a directory that already holds README.md.

Given a directory that already holds README.md
When main(["init", "shop", "--dir", dir]) runs
Then it returns 0, prints "Skipped README.md (exists)" and
"Created dmt_project.yml", and README.md is unchanged.
"""

import dmt_init


ORIGINAL_README = "# My own README\n\nHand-written content that must survive.\n"


def test_ac_init_004_existing_readme_is_skipped_and_unchanged(tmp_path, capsys):
    project_dir = tmp_path / "shop_project"
    project_dir.mkdir()
    readme = project_dir / "README.md"
    readme.write_bytes(ORIGINAL_README.encode("utf-8"))
    original_bytes = readme.read_bytes()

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

    # README.md is unchanged, byte for byte.
    assert readme.is_file()
    assert readme.read_bytes() == original_bytes

    # README.md was not reported as created.
    assert "Created README.md" not in out, out

    # The non-existing files were actually created.
    assert (project_dir / "dmt_project.yml").is_file()