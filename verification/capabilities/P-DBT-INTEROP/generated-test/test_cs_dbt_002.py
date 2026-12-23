# hotdocs-criterion: sha256:3e001416f1cad89e314c1b803408aee8bd5c0250b4597793579d0dc581ba354d
"""CS-DBT-002: a profiles.yml found only in ~/.dbt/ supplies the selected target.

Given a profiles.yml only in ~/.dbt/ holding the project's profile
When "dmt debug" runs
Then it reports that profile's target as the selected target
"""

import os

import deploy_task


TARGET_NAME = "dbt_home_target"


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def test_debug_reports_target_from_profiles_in_home_dbt(tmp_path, monkeypatch, capfd):
    home = tmp_path / "home"
    home.mkdir()
    project = tmp_path / "project"
    project.mkdir()

    # A fresh HOME: no ~/.dmt/, only ~/.dbt/profiles.yml.
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("DMT_PROFILES_DIR", "DMT_TARGET", "DBT_PROFILES_DIR", "DBT_TARGET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(project)

    _write(
        str(project / "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    _write(
        str(project / "models" / "customer.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n",
    )

    db_path = str(project / "dev.duckdb")
    _write(
        str(home / ".dbt" / "profiles.yml"),
        "shop:\n"
        "  target: " + TARGET_NAME + "\n"
        "  outputs:\n"
        "    " + TARGET_NAME + ":\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )

    # Preconditions: the profile exists only under ~/.dbt/.
    assert not (project / "profiles.yml").exists()
    assert not (home / ".dmt").exists()
    assert (home / ".dbt" / "profiles.yml").is_file()

    # No --profiles-dir: the file must be found by the ~/.dbt/ fallback.
    code = deploy_task.main(["debug", "--project-dir", str(project)])
    captured = capfd.readouterr()
    output = captured.out + captured.err

    # Exit 3 would mean a configuration error, i.e. the profile was not found.
    assert code != 3, output
    assert TARGET_NAME in output, output