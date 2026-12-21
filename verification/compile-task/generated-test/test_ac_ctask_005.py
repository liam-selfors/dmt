# hotdocs-criterion: sha256:c10510962667db4a1caa1f1d3c2416b681603a1c0c943ec60dfeb55e9e47e980
import os

import compile_task


VALID_A = (
    "version: 1\n"
    "entities:\n"
    "  - name: a\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
)

INVALID_B = (
    "version: 1\n"
    "entities:\n"
    "  - name: b\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "        nullable: \"yes\"\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w", encoding="utf-8") as fh:
        fh.write(text)


def test_ac_ctask_005_parse_reports_schema_issues(tmp_path, capsys):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(project_dir / "models" / "a.yml", VALID_A)
    _write(project_dir / "models" / "b.yml", INVALID_B)

    capsys.readouterr()
    rc = compile_task.main(["parse", "--project-dir", str(project_dir)])
    out = capsys.readouterr().out

    assert rc == 1, out
    assert "models/b.yml:" in out, out
    assert "E102" in out, out
    assert "Parsed 2 model file(s)" in out, out

    os.remove(str(project_dir / "models" / "b.yml"))

    rc2 = compile_task.main(["parse", "--project-dir", str(project_dir)])
    out2 = capsys.readouterr().out

    assert rc2 == 0, out2
    assert "Parsed 1 model file(s)" in out2, out2
    assert "E102" not in out2, out2