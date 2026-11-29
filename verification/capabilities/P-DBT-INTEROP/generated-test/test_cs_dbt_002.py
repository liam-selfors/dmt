# hotdocs-criterion: sha256:847c8029103c3d30967c6679b150a8e7396e1eaad243a4da7520630c0c3d35ff
"""CS-DBT-002: a profiles.yml found only in ~/.dbt/ is shared with dbt.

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


TARGET_NAME = "dbt_home_target"


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "customer.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string(320)\n",
        encoding="utf-8",
    )


def _write_home_profiles(home_dir, project_dir):
    dbt_dir = home_dir / ".dbt"
    dbt_dir.mkdir(parents=True, exist_ok=True)
    db_path = str((project_dir / "dev.duckdb").resolve())
    (dbt_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: " + TARGET_NAME + "\n"
        + "  outputs:\n"
        + "    " + TARGET_NAME + ":\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
        encoding="utf-8",
    )
    return dbt_dir


def test_cs_dbt_002_debug_reports_target_from_home_dbt_profiles(
    tmp_path, monkeypatch, capfd
):
    project_dir = (tmp_path / "project").resolve()
    home_dir = (tmp_path / "home").resolve()
    _write_project(project_dir)
    dbt_dir = _write_home_profiles(home_dir, project_dir)

    # The profile lives only in ~/.dbt/: nowhere else on the search path.
    assert not (project_dir / "profiles.yml").exists()
    assert not (home_dir / ".dmt").exists()
    assert (dbt_dir / "profiles.yml").is_file()

    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("USERPROFILE", str(home_dir))
    for name in ("DMT_PROFILES_DIR", "DMT_TARGET", "DBT_PROFILES_DIR", "DBT_TARGET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(project_dir)

    assert os.path.expanduser("~") == str(home_dir)
    assert Path.home() == home_dir

    # No --profiles-dir: the profile must be found in ~/.dbt/.
    rc = deploy_task.main(["debug", "--project-dir", str(project_dir)])
    captured = capfd.readouterr()
    output = captured.out + captured.err

    assert rc == 0, "dmt debug exited " + repr(rc) + "; output:\n" + output
    assert TARGET_NAME in output, (
        "dmt debug did not report the ~/.dbt/ profile's target "
        + repr(TARGET_NAME)
        + "; output:\n"
        + output
    )