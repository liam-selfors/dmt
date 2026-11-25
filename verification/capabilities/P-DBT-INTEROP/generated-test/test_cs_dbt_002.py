# hotdocs-criterion: sha256:3e506927b808b0febc7b9930b3ed2c7eb953940690d7db2be64cd40967471228
import os
from pathlib import Path

import deploy_task


SELECTED_TARGET = "homedevtarget"
OTHER_TARGET = "unusedalt"


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    models = project_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    (models / "core.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n",
        encoding="utf-8",
    )


def _write_home_profiles(home_dir, project_dir):
    dbt_dir = home_dir / ".dbt"
    dbt_dir.mkdir(parents=True, exist_ok=True)
    db_path = str((project_dir / "dev.duckdb").resolve())
    text = (
        "shop:\n"
        "  target: " + SELECTED_TARGET + "\n"
        "  outputs:\n"
        "    " + SELECTED_TARGET + ":\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
        "    " + OTHER_TARGET + ":\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (dbt_dir / "profiles.yml").write_text(text, encoding="utf-8")
    return dbt_dir


def test_cs_dbt_002_debug_uses_profile_from_home_dbt(tmp_path, monkeypatch, capfd):
    home_dir = tmp_path / "home"
    home_dir.mkdir()
    project_dir = tmp_path / "project"
    _write_project(project_dir)
    _write_home_profiles(home_dir, project_dir)

    # Only ~/.dbt/ holds a profiles.yml: no flag, no env override,
    # none in the project directory, none in ~/.dmt/.
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("USERPROFILE", str(home_dir))
    for name in ("DMT_PROFILES_DIR", "DMT_TARGET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)

    assert not (project_dir / "profiles.yml").exists()
    assert not (home_dir / ".dmt").exists()
    assert (home_dir / ".dbt" / "profiles.yml").is_file()
    assert Path(os.path.expanduser("~")).resolve() == home_dir.resolve()

    rc = deploy_task.main(["debug", "--project-dir", str(project_dir)])
    captured = capfd.readouterr()
    output = captured.out + captured.err

    # A configuration error (exit 3) would mean the profile was not found.
    assert rc != 3, output
    assert rc == 0, output
    assert SELECTED_TARGET in output, output