# hotdocs-criterion: sha256:83eb965918839b4d1458e9054c4ccffafea18c21975ef85b600167af581af9de
import json
import os

import compile_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_ac_ctask_009_deps_clean_schema_without_profiles(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    work = tmp_path / "work"
    work.mkdir()
    shop = work / "shop"
    dims = work / "dims"

    _write(str(shop / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    _write(str(dims / "dmt_project.yml"), "name: dims\nconfig-version: 1\n")
    _write(str(shop / "packages.yml"), "packages:\n  - local: ../dims\n")
    _write(str(shop / "target" / "manifest.json"), "{}\n")

    # No profiles.yml anywhere.
    for p in [shop / "profiles.yml", dims / "profiles.yml",
              home / ".dmt" / "profiles.yml", home / ".dbt" / "profiles.yml"]:
        assert not p.exists()

    empty_cwd = tmp_path / "cwd"
    empty_cwd.mkdir()
    monkeypatch.chdir(str(empty_cwd))

    capsys.readouterr()

    # deps
    rc = compile_task.main(["deps", "--project-dir", str(shop)])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Installed dims (local)" in out
    assert (shop / "dmt_packages").is_dir()

    # clean
    assert (shop / "target").is_dir()
    rc = compile_task.main(["clean", "--project-dir", str(shop)])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert not (shop / "target").exists()
    assert not (shop / "dmt_packages").exists()
    assert "target" in out
    assert "dmt_packages" in out

    # schema
    rc = compile_task.main(["schema"])
    out = capsys.readouterr().out
    assert rc in (0, None)
    data = json.loads(out)
    assert isinstance(data, dict)
    assert data["$id"] == "https://dmt.dev/schemas/model-file/v1.json"