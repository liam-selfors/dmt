# hotdocs-criterion: sha256:f8d5d575b51784fc3a7fa374d704ef1efc0037584c03d485e4f9045c5591a18e
import os

import pytest

import deploy_task


SECRET = "s3cr3t-Value-91"


def _write_project(tmp_path, outputs_text):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n" + outputs_text,
        encoding="utf-8",
    )
    return str(project_dir)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))


def test_debug_postgres_connection_failure_masks_secret(tmp_path, capfd):
    outputs = (
        "      type: postgres\n"
        "      host: 127.0.0.1\n"
        "      port: 1\n"
        "      user: u\n"
        "      password: " + repr(SECRET) + "\n"
        "      dbname: d\n"
        "      schema: public\n"
        "      connect_retries: 0\n"
    )
    project_dir = _write_project(tmp_path, outputs)

    rc = deploy_task.main(
        ["debug", "--project-dir", project_dir, "--log-format", "json"]
    )
    captured = capfd.readouterr()

    assert rc == 4, (captured.out, captured.err)
    assert "Connection test: FAILED" in captured.out
    assert "password: ***" in captured.out
    assert "user: u" in captured.out
    assert SECRET not in captured.out
    assert SECRET not in captured.err


def test_debug_duckdb_connection_ok(tmp_path, capfd):
    pytest.importorskip("duckdb")
    db_path = os.path.join(str(tmp_path), "dev.duckdb")
    outputs = (
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
        "      connect_retries: 0\n"
    )
    project_dir = _write_project(tmp_path, outputs)

    rc = deploy_task.main(
        ["debug", "--project-dir", project_dir, "--log-format", "json"]
    )
    captured = capfd.readouterr()

    assert rc == 0, (captured.out, captured.err)
    assert "Connection test: OK" in captured.out