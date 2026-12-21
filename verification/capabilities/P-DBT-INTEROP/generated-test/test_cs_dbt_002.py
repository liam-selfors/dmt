# hotdocs-criterion: sha256:b41fd5f3249cebce93664a5f3e34a7ee6c892e11a798c77e7cfb7373aa976f57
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


SELECTED_TARGET = "fromdbthome"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _isolate_environment(monkeypatch, home):
    # No profiles-dir or target override may come from the environment.
    for key in list(os.environ):
        if key.startswith("DMT_"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))


def test_cs_dbt_002_profile_in_dbt_home_selects_its_target(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    (project / "models").mkdir()

    _isolate_environment(monkeypatch, home)
    monkeypatch.chdir(project)

    _write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")

    db_path = str(project / "dev.duckdb")
    profiles_text = (
        "shop:\n"
        "  target: " + SELECTED_TARGET + "\n"
        "  outputs:\n"
        "    " + SELECTED_TARGET + ":\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    _write(home / ".dbt" / "profiles.yml", profiles_text)

    # Preconditions: the profile exists only in ~/.dbt/.
    assert not (project / "profiles.yml").exists()
    assert not (home / ".dmt").exists()
    assert (home / ".dbt" / "profiles.yml").is_file()

    rc = deploy_task.main(["debug", "--project-dir", str(project)])
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert rc == 0, "dmt debug failed with exit code " + repr(rc) + ":\n" + output
    assert SELECTED_TARGET in output, (
        "dmt debug did not report the ~/.dbt/ profile's target "
        + repr(SELECTED_TARGET)
        + " as the selected target:\n"
        + output
    )