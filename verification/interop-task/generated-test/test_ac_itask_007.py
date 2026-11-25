# hotdocs-criterion: sha256:88bec0db95062b7eba7625501c01b73455fd8b114bc3fde6011568fa932202d2
import os
import re

import interop_task


def _files_under(root):
    found = set()
    for dirpath, _dirnames, filenames in os.walk(root):
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            found.add(os.path.relpath(full, root).replace(os.sep, "/"))
    return found


def test_ac_itask_007_ddl_import_fold_case_and_merge(tmp_path, monkeypatch, capsys):
    project = tmp_path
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
    capsys.readouterr()

    s_dir = project / "s"
    assert s_dir.is_dir()
    assert _files_under(str(s_dir)) == {"public/customer.yml", "public/thing.yml"}

    rc = interop_task.main(
        ["import", "ddl", "--project-dir", d, "--dialect", "postgres",
         "--out", "p", "a.sql", "b.sql"]
    )
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert rc == 0

    p_dir = project / "p"
    assert p_dir.is_dir()
    assert _files_under(str(p_dir)) == {"public/Customer.yml", "public/Thing.yml"}

    thing_text = (p_dir / "public" / "Thing.yml").read_text(encoding="utf-8")
    assert re.search(r"name:\s*['\"]?Thing['\"]?\s*$", thing_text, re.MULTILINE)
    assert re.search(r"name:\s*['\"]?id['\"]?\s*$", thing_text, re.MULTILINE)
    assert re.search(r"name:\s*['\"]?x['\"]?\s*$", thing_text, re.MULTILINE)

    assert "Imported 2 table(s)" in output
    assert (
        "warning: table public.thing is defined again in b.sql; "
        "the later definition replaces the earlier one"
    ) in output