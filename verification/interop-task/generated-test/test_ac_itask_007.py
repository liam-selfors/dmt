# hotdocs-criterion: sha256:1eb79375c7b4187c7a579156930e299991e8f411c2990df3444e62b51aee850e
import os
import re
from pathlib import Path

import interop_task


def _files_under(root):
    root = Path(root)
    if not root.is_dir():
        return set()
    return {
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file()
    }


def test_ac_itask_007_import_ddl_fold_case_and_merge(tmp_path, monkeypatch, capsys):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project / "a.sql").write_text(
        'CREATE TABLE "Customer" (id BIGINT PRIMARY KEY);\n'
        "CREATE TABLE Thing (id INT);\n",
        encoding="utf-8",
    )
    (project / "b.sql").write_text(
        "CREATE TABLE Thing (id INT, x INT);\n", encoding="utf-8"
    )
    monkeypatch.chdir(project)
    d = str(project)

    interop_task.main(
        ["import", "ddl", "--project-dir", d, "--dialect", "snowflake",
         "--out", "s", "a.sql"]
    )
    assert _files_under(project / "s") == {
        "public/customer.yml",
        "public/thing.yml",
    }
    capsys.readouterr()

    rc = interop_task.main(
        ["import", "ddl", "--project-dir", d, "--dialect", "postgres",
         "--out", "p", "a.sql", "b.sql"]
    )
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert rc == 0
    assert _files_under(project / "p") == {
        "public/Customer.yml",
        "public/Thing.yml",
    }

    thing = (project / "p" / "public" / "Thing.yml").read_text(encoding="utf-8")
    assert re.search(r"name:\s*['\"]?Thing['\"]?\s*$", thing, re.MULTILINE), thing
    assert re.search(r"name:\s*['\"]?id['\"]?\s*$", thing, re.MULTILINE), thing
    assert re.search(r"name:\s*['\"]?x['\"]?\s*$", thing, re.MULTILINE), thing

    assert "Imported 2 table(s)" in captured.out
    assert (
        "warning: table public.thing is defined again in b.sql; "
        "the later definition replaces the earlier one"
    ) in output