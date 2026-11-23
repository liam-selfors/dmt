# hotdocs-criterion: sha256:3fe3ead7d8d35087d7aad80d43c6fe4a28360af86e2a88b8439858159f643a51
import dmt_init


def test_ac_init_004_existing_readme_is_skipped_and_unchanged(tmp_path, capsys):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    readme = project_dir / "README.md"
    original = b"# My own readme\n\nDo not touch.\n"
    readme.write_bytes(original)

    rc = dmt_init.main(["init", "shop", "--dir", str(project_dir)])

    captured = capsys.readouterr()
    out = captured.out + captured.err

    assert rc == 0
    assert "Skipped README.md (exists)" in out
    assert "Created dmt_project.yml" in out
    assert "Created README.md" not in out
    assert readme.read_bytes() == original
    assert (project_dir / "dmt_project.yml").is_file()