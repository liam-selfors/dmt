# hotdocs-criterion: sha256:d2bd16fd3cdda5448d8e74d5bce677318ac7eb405864a4bf612bef0c3b3c5f35
"""CS-DBT-002: a profiles.yml found only in ~/.dbt/ supplies the selected target.

Given a profiles.yml only in ~/.dbt/ holding the project's profile
When "dmt debug" runs
Then it reports that profile's target as the selected target
"""

import os

import deploy_task


TARGET_NAME = "dbt_home_target_7q"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_cs_dbt_002_debug_uses_profile_from_home_dbt(tmp_path, monkeypatch, capfd):
    home = tmp_path / "home"
    project = tmp_path / "project"
    home.mkdir()
    project.mkdir()

    # A fresh home: no ~/.dmt/, only ~/.dbt/profiles.yml.
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    # Make sure no environment override picks another profiles dir or target.
    for name in ("DMT_PROFILES_DIR", "DMT_TARGET", "DBT_PROFILES_DIR", "DBT_TARGET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(project)

    _write(
        project / "dmt_project.yml",
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        project / "models" / "customer.yml",
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n",
    )

    db_path = str(project / "dev.duckdb")
    profiles_text = (
        "shop:\n"
        + "  target: " + TARGET_NAME + "\n"
        + "  outputs:\n"
        + "    " + TARGET_NAME + ":\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    _write(home / ".dbt" / "profiles.yml", profiles_text)

    # Preconditions: the profile exists only in ~/.dbt/.
    assert not (project / "profiles.yml").exists()
    assert not (home / ".dmt").exists()
    assert os.path.isfile(str(home / ".dbt" / "profiles.yml"))

    # No --profiles-dir: the profile must be discovered in ~/.dbt/.
    code = deploy_task.main(["debug", "--project-dir", str(project)])

    captured = capfd.readouterr()
    output = captured.out + captured.err

    assert TARGET_NAME in output, (
        "dmt debug did not report the ~/.dbt/ profile's target "
        + repr(TARGET_NAME)
        + " (exit code "
        + repr(code)
        + "); output was:\n"
        + output
    )
    # It must not have failed to find a profile (configuration error).
    assert code != 3, "dmt debug reported a configuration error:\n" + output