# hotdocs-criterion: sha256:cfda22b795df7ba1656137269edb3596f24f527fbf2f1b9ed0bd5ade655aef76
import json
import os

import compile_task


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_minimal_project(project_dir, name):
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: " + name + "\n" + "config-version: 1\n",
    )


def test_deps_clean_schema(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)

    shop = str(tmp_path / "shop")
    dims = str(tmp_path / "dims")
    make_minimal_project(shop, "shop")
    make_minimal_project(dims, "dims")

    write(
        os.path.join(shop, "packages.yml"),
        "packages:\n" + "  - local: " + "../dims" + "\n",
    )
    write(
        os.path.join(shop, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      schema: main\n"
        + "      path: dev.duckdb\n",
    )

    target_dir = os.path.join(shop, "target")
    os.makedirs(target_dir)
    write(os.path.join(target_dir, "manifest.json"), "{}")
    packages_dir = os.path.join(shop, "dmt_packages")

    capsys.readouterr()

    # deps
    rc = compile_task.main(["deps", "--project-dir", shop, "--profiles-dir", shop])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Installed dims (local)" in out
    assert os.path.isdir(packages_dir)

    # clean
    rc = compile_task.main(["clean", "--project-dir", shop, "--profiles-dir", shop])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert not os.path.exists(target_dir)
    assert not os.path.exists(packages_dir)
    assert "target" in out
    assert "dmt_packages" in out

    # schema
    rc = compile_task.main(["schema"])
    out = capsys.readouterr().out
    assert rc == 0, out
    data = json.loads(out)
    assert isinstance(data, dict)
    assert data["$id"] == "https://dmt.dev/schemas/model-file/v1.json"