# hotdocs-criterion: sha256:3aa33c712dfb017a38d27e2ad28ab245ee0b7949168b8df3f3ba8c09ab2c6876
import os

import dmt_init


def test_ac_init_004_existing_readme_is_skipped_and_unchanged(tmp_path, capsys):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    readme = project_dir / "README.md"
    original = "# pre-existing readme\n\nDo not overwrite me.\n"
    readme.write_text(original, encoding="utf-8")
    original_bytes = readme.read_bytes()

    rc = dmt_init.main(["init", "shop", "--dir", str(project_dir)])

    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert rc == 0, "expected exit code 0, got " + repr(rc) + "; output: " + repr(output)
    assert "Skipped README.md (exists)" in output, repr(output)
    assert "Created dmt_project.yml" in output, repr(output)

    # README.md is unchanged
    assert readme.read_bytes() == original_bytes

    # dmt_project.yml was actually created
    assert os.path.isfile(str(project_dir / "dmt_project.yml"))

    # README.md was not reported as created
    for line in output.splitlines():
        assert line.strip() != "Created README.md", repr(output)