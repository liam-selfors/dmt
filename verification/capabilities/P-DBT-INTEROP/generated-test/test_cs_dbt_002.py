# hotdocs-criterion: sha256:e018fc6f13ddd5746b448e01826380b90e3ba0646de4d0ddf3226a9b2fc573ca
"""CS-DBT-002: a profiles.yml found only in ~/.dbt/ supplies dmt's target.

Given a profiles.yml only in ~/.dbt/ holding the project's profile
When "dmt debug" runs
Then it reports that profile's target as the selected target
"""

import json
import os

import dbt_exporter  # noqa: F401
import dbt_importer  # noqa: F401
import deploy_task
import docs_task  # noqa: F401
import interop_task  # noqa: F401
import project_config  # noqa: F401


TARGET_NAME = "dbt_home_target"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_debug_reports_target_from_profiles_in_home_dbt(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    project = tmp_path / "project"
    home.mkdir()
    project.mkdir()

    # The project holds only what a real user writes, and no profiles.yml.
    _write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(
        project / "models" / "shop.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n",
    )

    db_path = str(project / "dev.duckdb")
    profiles_text = (
        "shop:\n"
        "  target: " + TARGET_NAME + "\n"
        "  outputs:\n"
        "    " + TARGET_NAME + ":\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    # profiles.yml exists only in ~/.dbt/; ~/.dmt/ is absent.
    _write(home / ".dbt" / "profiles.yml", profiles_text)
    assert not (home / ".dmt").exists()
    assert not (project / "profiles.yml").exists()

    # Point the home directory at the fake home, and make sure no earlier
    # search location or target override applies.
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for name in list(os.environ):
        if name.startswith("DMT_") or name == "DBT_PROFILES_DIR" or name == "DBT_TARGET":
            monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(project)

    # No --profiles-dir: the file must be found in ~/.dbt/.
    code = deploy_task.main(["debug", "--project-dir", str(project)])
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert TARGET_NAME in output, (
        "dmt debug did not report the profile's target "
        + repr(TARGET_NAME)
        + "; exit code "
        + repr(code)
        + ", output:\n"
        + output
    )
    # A configuration error (exit 3) would mean the profile was not found.
    assert code != 3, "dmt debug failed with a configuration error:\n" + output