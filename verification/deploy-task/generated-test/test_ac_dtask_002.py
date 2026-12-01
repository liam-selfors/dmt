# hotdocs-criterion: sha256:d9a699268860644d403c8f4a391728422666a0c086970a54727492ee67c7a90f
import os

import pytest

import deploy_task


SECRET = "s3cr3t-Value-91"


def _write_project(project_dir, profile_body):
    os.makedirs(project_dir, exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w", encoding="utf-8") as fh:
        fh.write("name: shop\n")
        fh.write("config-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w", encoding="utf-8") as fh:
        fh.write(profile_body)


def _isolate_env(monkeypatch, project_dir):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project_dir))


def test_debug_postgres_connection_failure_masks_secret(tmp_path, monkeypatch, capfd):
    project_dir = tmp_path / "shop"
    profile = (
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
    _write_project(str(project_dir), profile)
    _isolate_env(monkeypatch, project_dir)

    rc = deploy_task.main(
        ["debug", "--project-dir", str(project_dir), "--log-format", "json"]
    )
    out, err = capfd.readouterr()

    assert rc == 4, "stdout:\n" + out + "\nstderr:\n" + err
    assert "Connection test: FAILED" in out
    assert "password: ***" in out
    assert "user: u" in out
    assert SECRET not in out
    assert SECRET not in err


def test_debug_duckdb_connection_ok(tmp_path, monkeypatch, capfd):
    pytest.importorskip("duckdb")
    project_dir = tmp_path / "shop"
    db_path = str(tmp_path / "dev.duckdb")
    profile = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path).replace("'", '"') + "\n"
        "      schema: main\n"
    )
    _write_project(str(project_dir), profile)
    _isolate_env(monkeypatch, project_dir)

    rc = deploy_task.main(
        ["debug", "--project-dir", str(project_dir), "--log-format", "json"]
    )
    out, err = capfd.readouterr()

    assert rc == 0, "stdout:\n" + out + "\nstderr:\n" + err
    assert "Connection test: OK" in out