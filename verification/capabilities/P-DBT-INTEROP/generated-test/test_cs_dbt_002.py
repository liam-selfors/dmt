# hotdocs-criterion: sha256:0141450517c80e5dd78aec0d618624fea5c46278e8adeed092c58650c9f09305
"""CS-DBT-002: a profiles.yml found only in ~/.dbt/ supplies the selected target.

Given a profiles.yml only in ~/.dbt/ holding the project's profile
When "dmt debug" runs
Then it reports that profile's target as the selected target
"""

import os
from pathlib import Path

import dbt_exporter  # noqa: F401
import dbt_importer  # noqa: F401
import deploy_task
import docs_task  # noqa: F401
import interop_task  # noqa: F401
import project_config  # noqa: F401


SELECTED_TARGET = "homedev"
OTHER_TARGET = "elsewhere"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_cs_dbt_002_profiles_in_home_dbt_select_profile_target(tmp_path, monkeypatch, capsys):
    project_dir = tmp_path / "project"
    home_dir = tmp_path / "home"
    project_dir.mkdir()
    home_dir.mkdir()

    # The project: dmt_project.yml and one model file, but no profiles.yml.
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(
        project_dir / "models" / "customer.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n",
    )

    # The profile, only in ~/.dbt/ (with ~ pointed at a fresh directory).
    db_path = str(project_dir / "dev.duckdb")
    other_db_path = str(project_dir / "other.duckdb")
    profiles_text = (
        "shop:\n"
        "  target: " + SELECTED_TARGET + "\n"
        "  outputs:\n"
        "    " + SELECTED_TARGET + ":\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
        "    " + OTHER_TARGET + ":\n"
        "      type: duckdb\n"
        "      path: " + repr(other_db_path) + "\n"
        "      schema: main\n"
    )
    _write(home_dir / ".dbt" / "profiles.yml", profiles_text)

    assert not (project_dir / "profiles.yml").exists()
    assert not (home_dir / ".dmt").exists()

    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("USERPROFILE", str(home_dir))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project_dir)
    assert os.path.expanduser("~") == str(home_dir)

    # No --profiles-dir: the profile must be found by the search order alone.
    rc = deploy_task.main(["debug", "--project-dir", str(project_dir)])
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert rc == 0, output
    assert SELECTED_TARGET in output, output
    # The selected target is the profile's `target`, not merely any output name.
    lines_with_target = [line for line in output.splitlines() if "target" in line.lower()]
    assert any(SELECTED_TARGET in line for line in lines_with_target), output
    assert not any(
        OTHER_TARGET in line and SELECTED_TARGET not in line for line in lines_with_target
    ), output