# hotdocs-criterion: sha256:997e5b7f49965bb70561db9986091aa4dfdbddfef412aa056bb5758e44f55c03
"""CS-DBT-002: a profiles.yml only in ~/.dbt/ is found and its target selected.

Given a profiles.yml only in ~/.dbt/ holding the project's profile
When "dmt debug" runs
Then it reports that profile's target as the selected target
"""

import os

import dbt_exporter  # noqa: F401
import dbt_importer  # noqa: F401
import deploy_task
import docs_task  # noqa: F401
import interop_task  # noqa: F401
import project_config  # noqa: F401


TARGET_NAME = "homedbtsel"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_profile_only_in_home_dbt_is_used_by_debug(tmp_path, monkeypatch, capsys):
    project_dir = tmp_path / "project"
    home_dir = tmp_path / "home"
    work_dir = tmp_path / "work"
    project_dir.mkdir()
    home_dir.mkdir()
    work_dir.mkdir()

    # Minimal project, with no profiles.yml in the project directory.
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(project_dir / "models" / "customer.yml",
           "version: 1\n"
           "entities:\n"
           "  - name: customer\n"
           "    columns:\n"
           "      - name: customer_id\n"
           "        type: bigint\n"
           "        primary_key: true\n")

    duckdb_path = str(project_dir / "dev.duckdb")
    profiles_text = (
        "shop:\n"
        "  target: " + TARGET_NAME + "\n"
        "  outputs:\n"
        "    " + TARGET_NAME + ":\n"
        "      type: duckdb\n"
        "      path: " + repr(duckdb_path) + "\n"
        "      schema: main\n"
    )
    # The profile lives only in ~/.dbt/ (no ~/.dmt/, no env var, no flag).
    _write(home_dir / ".dbt" / "profiles.yml", profiles_text)
    assert not (home_dir / ".dmt").exists()
    assert not (project_dir / "profiles.yml").exists()

    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("USERPROFILE", str(home_dir))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(str(work_dir))

    rc = deploy_task.main(["debug", "--project-dir", str(project_dir)])
    captured = capsys.readouterr()
    output = captured.out + captured.err

    # A configuration error (exit 3) would mean the profile was not found.
    assert rc != 3, output
    assert TARGET_NAME in output, output
    assert os.path.exists(str(home_dir / ".dbt" / "profiles.yml"))