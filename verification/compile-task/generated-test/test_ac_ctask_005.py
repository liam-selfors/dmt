# hotdocs-criterion: sha256:fa28e675b262511ca84df223a7021682aa290eb7dd294407fb1aa05005181d37
import os

import compile_task


A_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: a\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "    primary_key: [id]\n"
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
    project = tmp_path / "shop"
    project.mkdir()
    _write(str(project / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    _write(str(project / "models" / "a.yml"), A_YML)
    _write(str(project / "models" / "b.yml"), B_YML)

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(str(tmp_path))

    capsys.readouterr()
    rc = compile_task.main(["parse", "--project-dir", str(project)])
    out = capsys.readouterr().out
    assert rc == 1, out
    assert "models/b.yml:" in out, out
    assert "E102" in out, out
    assert "Parsed 2 model file(s)" in out, out

    os.remove(str(project / "models" / "b.yml"))

    rc = compile_task.main(["parse", "--project-dir", str(project)])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Parsed 1 model file(s)" in out, out
    assert "E102" not in out, out