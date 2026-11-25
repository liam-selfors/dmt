# hotdocs-criterion: sha256:cc34376cc61fe6118c9235893341b0d04445161a30dbb7f32a294fe56eb680a3
import os

import compile_task


DMT_PROJECT = "name: shop\nconfig-version: 1\n"

A_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: a\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
)

B_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: b\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "        nullable: \"yes\"\n"
)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_parse_reports_schema_issue_and_returns_1(tmp_path, capsys, monkeypatch):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    write(str(project_dir / "dmt_project.yml"), DMT_PROJECT)
    write(str(project_dir / "models" / "a.yml"), A_YML)
    write(str(project_dir / "models" / "b.yml"), B_YML)

    monkeypatch.chdir(str(tmp_path))

    rc = compile_task.main(["parse", "--project-dir", str(project_dir)])
    captured = capsys.readouterr()
    out = captured.out

    assert rc == 1, "expected exit 1, got " + repr(rc) + "; stdout=" + repr(out) + " stderr=" + repr(captured.err)
    assert "models/b.yml:" in out, out
    assert "E102" in out, out
    assert "Parsed 2 model file(s)" in out, out