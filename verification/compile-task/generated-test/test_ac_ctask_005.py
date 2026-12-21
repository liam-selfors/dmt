# hotdocs-criterion: sha256:c10510962667db4a1caa1f1d3c2416b681603a1c0c943ec60dfeb55e9e47e980
import os

import compile_task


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


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_ac_ctask_005_parse_reports_schema_issues(tmp_path, capsys, monkeypatch):
    for name in ("DMT_TARGET", "DMT_PROFILES_DIR"):
        monkeypatch.delenv(name, raising=False)

    project = tmp_path / "shop"
    project.mkdir()
    _write(str(project / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    _write(str(project / "models" / "a.yml"), A_YML)
    _write(str(project / "models" / "b.yml"), B_YML)

    project_dir = str(project)

    capsys.readouterr()
    rc = compile_task.main(["parse", "--project-dir", project_dir])
    out = capsys.readouterr().out
    assert rc == 1, out
    assert "models/b.yml:" in out
    assert "E102" in out
    assert "Parsed 2 model file(s)" in out

    os.remove(str(project / "models" / "b.yml"))

    rc2 = compile_task.main(["parse", "--project-dir", project_dir])
    out2 = capsys.readouterr().out
    assert rc2 == 0, out2
    assert "Parsed 1 model file(s)" in out2
    assert "E102" not in out2