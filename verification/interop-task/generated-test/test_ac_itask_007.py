# hotdocs-criterion: sha256:a0afd199a160a8d60eb7b41fa6fd37723a55acf133b4def825a4dfb9f0579644
import os
import re
from pathlib import Path

import interop_task


def _files_under(root):
    result = set()
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            full = Path(dirpath) / name
            result.add(full.relative_to(root).as_posix())
    return result


def _has_name(text, name):
    pattern = r"name:\s*['\"]?" + re.escape(name) + r"['\"]?\s*$"
    return re.search(pattern, text, re.MULTILINE) is not None


def test_import_ddl_folds_case_and_merges_redefined_tables(tmp_path, monkeypatch, capsys):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n", encoding="utf-8")
    (project / "a.sql").write_text(
        'CREATE TABLE "Customer" (id BIGINT PRIMARY KEY);\nCREATE TABLE Thing (id INT);\n',
        encoding="utf-8",
    )
    (project / "b.sql").write_text("CREATE TABLE Thing (id INT, x INT);\n", encoding="utf-8")
    monkeypatch.chdir(project)
    d = str(project)

    rc1 = interop_task.main(
        ["import", "ddl", "--project-dir", d, "--dialect", "snowflake", "--out", "s", "a.sql"]
    )
    assert rc1 == 0
    assert _files_under(project / "s") == {"public/customer.yml", "public/thing.yml"}

    capsys.readouterr()

    rc2 = interop_task.main(
        ["import", "ddl", "--project-dir", d, "--dialect", "postgres", "--out", "p", "a.sql", "b.sql"]
    )
    captured = capsys.readouterr()
    combined = captured.out + captured.err

    assert rc2 == 0
    assert _files_under(project / "p") == {"public/Customer.yml", "public/Thing.yml"}

    thing_text = (project / "p" / "public" / "Thing.yml").read_text(encoding="utf-8")
    assert _has_name(thing_text, "Thing")
    assert _has_name(thing_text, "id")
    assert _has_name(thing_text, "x")

    assert "Imported 2 table(s)" in combined
    assert (
        "warning: table public.thing is defined again in b.sql; "
        "the later definition replaces the earlier one"
    ) in combined