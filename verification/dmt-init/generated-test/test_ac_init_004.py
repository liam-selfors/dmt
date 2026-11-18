# hotdocs-criterion: sha256:8668257f6490ad075b0dba71352481ced4a85c0a32fef326db1f2aa954c60abf
import os

import dmt_init


def test_ac_init_004_existing_readme_is_skipped_and_reported(tmp_path, capsys):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    readme = project_dir / "README.md"
    original = b"# My own readme\n\nHand-written content that must survive.\n"
    readme.write_bytes(original)

    rc = dmt_init.main(["init", "shop", "--dir", str(project_dir)])

    captured = capsys.readouterr()
    out = captured.out + captured.err

    assert rc == 0, out
    assert "Skipped README.md (exists)" in out, out
    assert "Created dmt_project.yml" in out, out
    assert "Created README.md" not in out, out

    assert readme.read_bytes() == original
    assert os.path.isfile(project_dir / "dmt_project.yml")