# hotdocs-criterion: sha256:8648d165d13a599aaa339aa9fb897aed40d214a250378355fa2e8d121f0724ec
"""CS-DBT-002: a profiles.yml found only in ~/.dbt/ supplies the target "dmt debug" reports.

Given a profiles.yml only in ~/.dbt/ holding the project's profile
When "dmt debug" runs
Then it reports that profile's target as the selected target
"""

import os
import re

import deploy_task


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_cs_dbt_002_debug_reports_target_from_dbt_home_profiles(tmp_path, monkeypatch, capsys):
    project_dir = (tmp_path / "project").resolve()
    home_dir = (tmp_path / "home").resolve()
    project_dir.mkdir(parents=True)
    home_dir.mkdir(parents=True)

    # The project: dmt_project.yml and an (empty) model path; no profiles.yml here.
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    (project_dir / "models").mkdir()

    # profiles.yml only in ~/.dbt/ (no ~/.dmt/ exists in this fresh home).
    db_path = str(project_dir / "dev.duckdb")
    profiles_text = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    _write(home_dir / ".dbt" / "profiles.yml", profiles_text)

    assert not (project_dir / "profiles.yml").exists()
    assert not (home_dir / ".dmt").exists()

    # Point the home directory at the fresh one and make sure no other
    # search location or target override applies.
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("USERPROFILE", str(home_dir))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project_dir)

    capsys.readouterr()
    rc = deploy_task.main(["debug", "--project-dir", str(project_dir)])
    captured = capsys.readouterr()
    output = captured.out + captured.err

    # A missing or unreadable profile would be a configuration error (exit 3).
    assert rc != 3, "dmt debug reported a configuration error:\n" + output

    # Strip the temporary paths so that only reported names remain, then look
    # for the target name "dev" as a word (not the "dev.duckdb" file name).
    scrubbed = output
    for p in sorted({str(project_dir), str(home_dir), str(tmp_path.resolve()), str(tmp_path)}, key=len, reverse=True):
        scrubbed = scrubbed.replace(p, "")
    assert re.search(r"(?<![\w.])dev\b(?!\.duckdb)", scrubbed), (
        "dmt debug did not report the profile's target 'dev' as selected:\n" + output
    )