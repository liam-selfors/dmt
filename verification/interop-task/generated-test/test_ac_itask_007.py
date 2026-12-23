# hotdocs-criterion: sha256:543f5a750839e9d5d7e32ed853a7659f11fd794b7b007db8e9ac5eac1289753a
import os
import re

import interop_task


def _files_under(root):
    found = set()
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            full = os.path.join(dirpath, name)
            found.add(os.path.relpath(full, root).replace(os.sep, "/"))
    return found


def _names(text):
    names = []
    for line in text.splitlines():
        m = re.match(r"^\s*(?:-\s+)?name:\s*['\"]?([A-Za-z_][A-Za-z0-9_$]*)['\"]?\s*$", line)
        if m:
            names.append(m.group(1))
    return names


def test_ac_itask_007_import_ddl_merges_files_and_folds_case(tmp_path, monkeypatch, capfd):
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
    capfd.readouterr()

    s_dir = project / "s"
    assert s_dir.is_dir()
    assert _files_under(str(s_dir)) == {"public/customer.yml", "public/thing.yml"}

    rc = interop_task.main(
        ["import", "ddl", "--project-dir", d, "--dialect", "postgres",
         "--out", "p", "a.sql", "b.sql"]
    )
    captured = capfd.readouterr()
    assert rc == 0

    p_dir = project / "p"
    assert p_dir.is_dir()
    assert _files_under(str(p_dir)) == {"public/Customer.yml", "public/Thing.yml"}

    thing_text = (p_dir / "public" / "Thing.yml").read_text(encoding="utf-8")
    names = _names(thing_text)
    assert names, thing_text
    assert names[0] == "Thing", thing_text
    assert set(names[1:]) == {"id", "x"}, thing_text
    assert len(names[1:]) == 2, thing_text

    assert "Imported 2 table(s)" in captured.out
    combined = captured.out + captured.err
    assert (
        "warning: table public.thing is defined again in b.sql; "
        "the later definition replaces the earlier one"
    ) in combined