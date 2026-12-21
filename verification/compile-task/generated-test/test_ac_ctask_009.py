# hotdocs-criterion: sha256:83eb965918839b4d1458e9054c4ccffafea18c21975ef85b600167af581af9de
import json
import os

import compile_task


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_minimal_project(directory, name):
    directory.mkdir(parents=True, exist_ok=True)
    _write(directory / "dmt_project.yml", "name: " + name + "\nconfig-version: 1\n")


def test_ac_ctask_009_deps_clean_schema_without_profiles(tmp_path, monkeypatch, capsys):
    # No profiles.yml anywhere: HOME is an empty temp dir, DMT_PROFILES_DIR unset.
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)

    # Local package "dims".
    dims = tmp_path / "dims"
    _make_minimal_project(dims, "dims")

    # Project "shop" listing the local package.
    shop = tmp_path / "shop"
    _make_minimal_project(shop, "shop")
    _write(shop / "packages.yml", "packages:\n  - local: ../dims\n")

    # Existing target/ directory.
    target_dir = shop / "target"
    target_dir.mkdir()
    _write(target_dir / "manifest.json", "{}\n")

    # Sanity: no profiles.yml anywhere the search looks.
    assert not (shop / "profiles.yml").exists()
    assert not (home / ".dmt" / "profiles.yml").exists()
    assert not (home / ".dbt" / "profiles.yml").exists()
    assert "DMT_PROFILES_DIR" not in os.environ

    # dmt deps
    capsys.readouterr()
    rc_deps = compile_task.main(["deps", "--project-dir", str(shop)])
    deps_out = capsys.readouterr()
    assert rc_deps == 0, "deps returned " + repr(rc_deps) + "; stderr: " + deps_out.err
    assert "Installed dims (local)" in deps_out.out, deps_out.out

    packages_dir = shop / "dmt_packages"
    assert packages_dir.exists()

    # dmt clean
    rc_clean = compile_task.main(["clean", "--project-dir", str(shop)])
    clean_out = capsys.readouterr()
    assert rc_clean == 0, "clean returned " + repr(rc_clean) + "; stderr: " + clean_out.err
    assert not target_dir.exists()
    assert not packages_dir.exists()
    assert "target" in clean_out.out, clean_out.out
    assert "dmt_packages" in clean_out.out, clean_out.out

    # dmt schema
    compile_task.main(["schema"])
    schema_out = capsys.readouterr()
    schema = json.loads(schema_out.out)
    assert isinstance(schema, dict)
    assert schema["$id"] == "https://dmt.dev/schemas/model-file/v1.json"