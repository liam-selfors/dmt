# hotdocs-criterion: sha256:ed3601ca0670c9598f3a84c9b0218c4e799f1c91f682d643cadfc9431cd8f824
import json
import os

import compile_task


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _minimal_project(directory, name):
    _write(
        directory / "dmt_project.yml",
        "name: " + name + "\n" + "config-version: 1\n",
    )


def test_ac_ctask_009_deps_clean_schema_without_profiles(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    work = tmp_path / "work"
    shop = work / "shop"
    dims = work / "dims"
    _minimal_project(shop, "shop")
    _minimal_project(dims, "dims")
    _write(shop / "packages.yml", "packages:\n  - local: ../dims\n")
    (shop / "target").mkdir()
    _write(shop / "target" / "manifest.json", "{}\n")

    # No profiles.yml anywhere reachable.
    assert not (shop / "profiles.yml").exists()
    assert not (home / ".dmt").exists()
    assert not (home / ".dbt").exists()

    empty_cwd = tmp_path / "cwd"
    empty_cwd.mkdir()
    monkeypatch.chdir(empty_cwd)

    capsys.readouterr()

    # deps
    rc = compile_task.main(["deps", "--project-dir", str(shop)])
    deps_out = capsys.readouterr().out
    assert rc == 0, deps_out
    assert "Installed dims (local)" in deps_out
    assert (shop / "dmt_packages").exists()

    # clean
    rc = compile_task.main(["clean", "--project-dir", str(shop)])
    clean_out = capsys.readouterr().out
    assert rc == 0, clean_out
    assert not (shop / "target").exists()
    assert not (shop / "dmt_packages").exists()
    assert "target" in clean_out
    assert "dmt_packages" in clean_out

    # schema
    compile_task.main(["schema"])
    schema_out = capsys.readouterr().out
    data = json.loads(schema_out)
    assert isinstance(data, dict)
    assert data["$id"] == "https://github.com/liam-selfors/dmt/schemas/model-file/v1.json"