# hotdocs-criterion: sha256:ca3ed735a7d4fd536edff17bad48ba997db32256a809ecbdac510636e7675bf1
"""AC-CTASK-009: deps, clean and schema work without any profiles.yml."""

import json
import os

import compile_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _minimal_project(directory, name):
    _write(
        os.path.join(directory, "dmt_project.yml"),
        "name: " + name + "\n" + "config-version: 1\n",
    )


def test_deps_clean_schema_without_profiles(tmp_path, monkeypatch, capsys):
    base = tmp_path / "work"
    base.mkdir()
    home = tmp_path / "home"
    home.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(str(base))

    shop = base / "shop"
    dims = base / "dims"
    shop.mkdir()
    dims.mkdir()
    _minimal_project(str(shop), "shop")
    _minimal_project(str(dims), "dims")
    _write(
        os.path.join(str(shop), "packages.yml"),
        "packages:\n" + "  - local: " + "../dims" + "\n",
    )

    target_dir = shop / "target"
    target_dir.mkdir()
    _write(os.path.join(str(target_dir), "manifest.json"), "{}\n")

    # No profiles.yml anywhere.
    assert not (shop / "profiles.yml").exists()
    assert not (home / ".dmt" / "profiles.yml").exists()
    assert not (home / ".dbt" / "profiles.yml").exists()

    capsys.readouterr()

    # deps
    rc = compile_task.main(["deps", "--project-dir", str(shop)])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Installed dims (local)" in out

    packages_dir = shop / "dmt_packages"
    assert packages_dir.is_dir()
    assert target_dir.is_dir()

    # clean
    rc = compile_task.main(["clean", "--project-dir", str(shop)])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert not target_dir.exists()
    assert not packages_dir.exists()
    assert "target" in out
    assert "dmt_packages" in out

    # schema
    compile_task.main(["schema"])
    out = capsys.readouterr().out
    schema = json.loads(out)
    assert isinstance(schema, dict)
    assert schema["$id"] == "https://dmt.dev/schemas/model-file/v1.json"