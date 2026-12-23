# hotdocs-criterion: sha256:07d4ab68e061317e168bea86bffc241037f0485dd54fe7c07c682f1b9cd30254
import os

import pytest

import deploy_task


SECRET = "s3cr3t-Value-91"


def _write_project(project_dir, profile_body):
    os.makedirs(project_dir, exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\n" + "config-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(profile_body)


def _postgres_profiles():
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      host: 127.0.0.1\n"
        "      port: 1\n"
        "      user: u\n"
        "      password: " + repr(SECRET).replace("'", '"') + "\n"
        "      dbname: d\n"
        "      schema: public\n"
        "      connect_retries: 0\n"
    )


def _duckdb_profiles(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
        "      connect_retries: 0\n"
    )


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_debug_postgres_connection_failure_masks_password(isolated_env, monkeypatch, capsys):
    project_dir = str(isolated_env / "proj")
    _write_project(project_dir, _postgres_profiles())
    monkeypatch.setenv("DMT_PROFILES_DIR", project_dir)

    rc = deploy_task.main(["debug", "--project-dir", project_dir, "--log-format", "json"])
    captured = capsys.readouterr()

    assert rc == 4, (captured.out, captured.err)
    assert "Connection test: FAILED" in captured.out
    assert "password: ***" in captured.out
    assert "user: u" in captured.out
    assert SECRET not in captured.out
    assert SECRET not in captured.err


def test_debug_duckdb_connection_ok(isolated_env, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    project_dir = str(isolated_env / "proj")
    db_path = str(isolated_env / "dev.duckdb")
    _write_project(project_dir, _duckdb_profiles(db_path))
    monkeypatch.setenv("DMT_PROFILES_DIR", project_dir)

    rc = deploy_task.main(["debug", "--project-dir", project_dir, "--log-format", "json"])
    captured = capsys.readouterr()

    assert rc == 0, (captured.out, captured.err)
    assert "Connection test: OK" in captured.out