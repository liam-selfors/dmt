# hotdocs-criterion: sha256:722517142241889d490bbcf812514811cf719064a56d450573fe6cbde7e01f30
import os
import re

import interop_task


def _files_under(root):
    found = set()
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root)
            found.add(rel.replace(os.sep, "/"))
    return found


def _has_name(text, value):
    pattern = r"name:\s*['\"]?" + re.escape(value) + r"['\"]?\s*$"
    return re.search(pattern, text, re.MULTILINE) is not None


def test_ac_itask_007_import_ddl_merges_files_and_folds_case(tmp_path, monkeypatch, capsys):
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
        "CREATE TABLE Thing (id INT, x INT);\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(project)
    d = str(project)

    # First run: snowflake folds names to lower case.
    interop_task.main(
        ["import", "ddl", "--project-dir", d, "--dialect", "snowflake",
         "--out", "s", "a.sql"]
    )
    capsys.readouterr()

    s_files = _files_under(str(project / "s"))
    assert s_files == {"public/customer.yml", "public/thing.yml"}, s_files

    # Second run: postgres preserves case; b.sql's Thing replaces a.sql's.
    rc = interop_task.main(
        ["import", "ddl", "--project-dir", d, "--dialect", "postgres",
         "--out", "p", "a.sql", "b.sql"]
    )
    captured = capsys.readouterr()
    combined = captured.out + captured.err

    assert rc == 0, combined

    p_files = _files_under(str(project / "p"))
    assert p_files == {"public/Customer.yml", "public/Thing.yml"}, p_files

    thing_text = (project / "p" / "public" / "Thing.yml").read_text(encoding="utf-8")
    assert _has_name(thing_text, "Thing"), thing_text
    assert _has_name(thing_text, "id"), thing_text
    assert _has_name(thing_text, "x"), thing_text

    assert "Imported 2 table(s)" in captured.out, combined
    assert (
        "warning: table public.thing is defined again in b.sql; "
        "the later definition replaces the earlier one"
    ) in combined, combined