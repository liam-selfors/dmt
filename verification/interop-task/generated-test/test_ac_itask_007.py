# hotdocs-criterion: sha256:9bda40a6f1d643b90677f4288803d06d1e85550676d8bd444ab3bc9d4638fe60
import os
import re

import interop_task


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _files_under(root):
    found = set()
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            full = os.path.join(dirpath, name)
            found.add(os.path.relpath(full, root).replace(os.sep, "/"))
    return found


def test_ac_itask_007_import_ddl_merge_and_fold_case(tmp_path, monkeypatch, capsys):
    project = tmp_path / "shop"
    project.mkdir()
    _write(str(project / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    _write(
        str(project / "a.sql"),
        'CREATE TABLE "Customer" (id BIGINT PRIMARY KEY);\n'
        "CREATE TABLE Thing (id INT);\n",
    )
    _write(str(project / "b.sql"), "CREATE TABLE Thing (id INT, x INT);\n")
    monkeypatch.chdir(str(project))
    d = str(project)

    # First run: snowflake folds names to lower case.
    rc1 = interop_task.main(
        ["import", "ddl", "--project-dir", d, "--dialect", "snowflake",
         "--out", "s", "a.sql"]
    )
    capsys.readouterr()
    assert rc1 == 0
    s_dir = project / "s"
    assert s_dir.is_dir()
    assert _files_under(str(s_dir)) == {"public/customer.yml", "public/thing.yml"}

    # Second run: postgres preserves case; b.sql's Thing replaces a.sql's.
    rc2 = interop_task.main(
        ["import", "ddl", "--project-dir", d, "--dialect", "postgres",
         "--out", "p", "a.sql", "b.sql"]
    )
    captured = capsys.readouterr()
    assert rc2 == 0

    p_dir = project / "p"
    assert p_dir.is_dir()
    assert _files_under(str(p_dir)) == {"public/Customer.yml", "public/Thing.yml"}

    thing_text = (p_dir / "public" / "Thing.yml").read_text(encoding="utf-8")
    assert re.search(r"name:\s*['\"]?Thing['\"]?\s*$", thing_text, re.MULTILINE), thing_text
    assert re.search(r"name:\s*['\"]?id['\"]?\s*$", thing_text, re.MULTILINE), thing_text
    assert re.search(r"name:\s*['\"]?x['\"]?\s*$", thing_text, re.MULTILINE), thing_text

    assert "Imported 2 table(s)" in captured.out
    combined = captured.out + captured.err
    assert (
        "warning: table public.thing is defined again in b.sql; "
        "the later definition replaces the earlier one"
    ) in combined