# hotdocs-criterion: sha256:e26a40ee0f057b07ede974c75a48395fe1d47ca3f63f1cb913ddc873014952d1
"""CS-DBT-002: a profiles.yml found only in ~/.dbt/ supplies the selected target.

Given a profiles.yml only in ~/.dbt/ holding the project's profile
When "dmt debug" runs
Then it reports that profile's target as the selected target
"""

import os

import dbt_exporter
import dbt_importer
import deploy_task
import docs_task
import interop_task
import project_config


TARGET_NAME = "dbt_home_target"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_cs_dbt_002_debug_reports_target_from_dot_dbt_profiles(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    # Isolate every profiles search location except ~/.dbt/.
    for name in list(os.environ):
        if name.startswith("DMT_"):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.chdir(elsewhere)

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

    # The profile names a non-default target so the report cannot come from a fallback.
    dev_path = str(project / "dev.duckdb")
    home_target_path = str(project / "home.duckdb")
    _write(
        home / ".dbt" / "profiles.yml",
        "shop:\n"
        "  target: " + TARGET_NAME + "\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(dev_path) + "\n"
        "      schema: main\n"
        "    " + TARGET_NAME + ":\n"
        "      type: duckdb\n"
        "      path: " + repr(home_target_path) + "\n"
        "      schema: main\n",
    )

    # Precondition: the profile exists only in ~/.dbt/.
    assert not (project / "profiles.yml").exists()
    assert not (home / ".dmt").exists()
    assert not (elsewhere / "profiles.yml").exists()

    rc = deploy_task.main(["debug", "--project-dir", str(project)])
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert rc == 0, output
    assert TARGET_NAME in output, output