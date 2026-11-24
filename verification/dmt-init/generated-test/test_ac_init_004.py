# hotdocs-criterion: sha256:b25f9c2e83bacdeb37786f50a2eed9cd854e4a6b5c1a6ced9719c0a50ebf92f6
import dmt_init


def test_ac_init_004_existing_readme_is_skipped_and_unchanged(tmp_path, capsys):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    readme = project_dir / "README.md"
    original = "# My own README\n\nhand-written content that must survive\n"
    readme.write_text(original, encoding="utf-8")
    original_bytes = readme.read_bytes()

    rc = dmt_init.main(["init", "shop", "--dir", str(project_dir)])

    captured = capsys.readouterr()
    out = captured.out

    assert rc == 0, "expected exit code 0, got " + repr(rc) + "; stderr: " + repr(captured.err)
    assert "Skipped README.md (exists)" in out, "missing skip line in output: " + repr(out)
    assert "Created dmt_project.yml" in out, "missing created line in output: " + repr(out)
    assert "Created README.md" not in out, "README.md must not be reported as created: " + repr(out)

    assert readme.is_file()
    assert readme.read_bytes() == original_bytes, "README.md was modified"
    assert (project_dir / "dmt_project.yml").is_file(), "dmt_project.yml was not created"