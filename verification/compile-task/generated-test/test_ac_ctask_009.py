# hotdocs-criterion: sha256:e5ae11cf13f5b33c7a07dd6b17d79b655088d21b0e6ad876e088425ff038fd8c
import json
import os

import compile_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _minimal_project(project_dir, name):
    os.makedirs(project_dir, exist_ok=True)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: " + name + "\n" + "config-version: 1\n",
    )


def test_ac_ctask_009_deps_clean_schema_without_profiles(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(str(elsewhere))

    shop = str(tmp_path / "shop")
    dims = str(tmp_path / "dims")
    _minimal_project(shop, "shop")
    _minimal_project(dims, "dims")
    _write(
        os.path.join(shop, "packages.yml"),
        "packages:\n" + "  - local: " + "../dims" + "\n",
    )
    target_dir = os.path.join(shop, "target")
    os.makedirs(target_dir)
    _write(os.path.join(target_dir, "manifest.json"), "{}\n")

    # No profiles.yml anywhere.
    assert not os.path.exists(os.path.join(shop, "profiles.yml"))
    assert not os.path.exists(os.path.join(str(home), ".dmt", "profiles.yml"))
    assert not os.path.exists(os.path.join(str(home), ".dbt", "profiles.yml"))

    capsys.readouterr()

    # deps
    rc = compile_task.main(["deps", "--project-dir", shop])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Installed dims (local)" in out
    packages_dir = os.path.join(shop, "dmt_packages")
    assert os.path.isdir(packages_dir)

    # clean
    rc = compile_task.main(["clean", "--project-dir", shop])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert not os.path.exists(target_dir)
    assert not os.path.exists(packages_dir)
    assert "target" in out
    assert "dmt_packages" in out

    # schema (no project needed)
    compile_task.main(["schema"])
    out = capsys.readouterr().out
    doc = json.loads(out)
    assert doc["$id"] == "https://dmt.dev/schemas/model-file/v1.json"