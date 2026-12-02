# hotdocs-criterion: sha256:84f283c9531f6cfb1db2785c8c79b02b71fe21022c26a4cd8c58f25804d4382c
import importlib.util
import os

import pytest

import deploy_task


SECRET = "s3cr3t-Value-91"


def write_project(project_dir, profile_body):
    os.makedirs(project_dir, exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w", encoding="utf-8") as f:
        f.write("name: shop\n" + "config-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w", encoding="utf-8") as f:
        f.write(profile_body)


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)


def test_debug_postgres_unreachable_masks_secret_and_returns_4(tmp_path, capsys):
    project_dir = str(tmp_path / "shop")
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
    write_project(project_dir, profile)

    rc = deploy_task.main(["debug", "--project-dir", project_dir, "--log-format", "json"])
    captured = capsys.readouterr()

    assert rc == 4, (captured.out, captured.err)
    assert "Connection test: FAILED" in captured.out
    assert "password: ***" in captured.out
    assert "user: u" in captured.out
    assert SECRET not in captured.out
    assert SECRET not in captured.err


@pytest.mark.skipif(importlib.util.find_spec("duckdb") is None, reason="duckdb driver not installed")
def test_debug_duckdb_connects_and_returns_0(tmp_path, capsys):
    project_dir = str(tmp_path / "shop")
    db_path = str(tmp_path / "dev.duckdb")
    profile = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path).replace("'", '"') + "\n"
        "      schema: main\n"
        "      connect_retries: 0\n"
    )
    write_project(project_dir, profile)

    rc = deploy_task.main(["debug", "--project-dir", project_dir, "--log-format", "json"])
    captured = capsys.readouterr()

    assert rc == 0, (captured.out, captured.err)
    assert "Connection test: OK" in captured.out