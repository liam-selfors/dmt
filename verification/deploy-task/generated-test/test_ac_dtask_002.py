# hotdocs-criterion: sha256:a445bbe3a0255e3475e8aedf46c48f0f1c97ee5436370ce7690e8bb4c429a901
"""AC-DTASK-002: dmt debug masks secret credentials and reports the connection test."""

import deploy_task

SECRET = "s3cr3t-Value-91"


def _write_project(project_dir, profiles_text):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(profiles_text, encoding="utf-8")


def _postgres_profiles():
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      host: " + repr("127.0.0.1") + "\n"
        "      port: 1\n"
        "      user: u\n"
        "      password: " + repr(SECRET) + "\n"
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
        "      path: " + repr(str(db_path)) + "\n"
        "      schema: main\n"
        "      connect_retries: 0\n"
    )


def _clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)


def test_debug_postgres_unreachable_masks_password_and_fails(tmp_path, monkeypatch, capfd):
    _clean_env(monkeypatch, tmp_path)
    project_dir = tmp_path / "shop"
    _write_project(project_dir, _postgres_profiles())
    capfd.readouterr()

    rc = deploy_task.main(
        ["debug", "--project-dir", str(project_dir), "--log-format", "json"]
    )
    out, err = capfd.readouterr()

    assert rc == 4, "expected exit 4, got %r\nstdout:\n%s\nstderr:\n%s" % (rc, out, err)
    assert "Connection test: FAILED" in out
    assert "password: ***" in out
    assert "user: u" in out
    assert SECRET not in out
    assert SECRET not in err


def test_debug_duckdb_connection_ok(tmp_path, monkeypatch, capfd):
    _clean_env(monkeypatch, tmp_path)
    project_dir = tmp_path / "shop"
    _write_project(project_dir, _duckdb_profiles(tmp_path / "dev.duckdb"))
    capfd.readouterr()

    rc = deploy_task.main(
        ["debug", "--project-dir", str(project_dir), "--log-format", "json"]
    )
    out, err = capfd.readouterr()

    assert rc == 0, "expected exit 0, got %r\nstdout:\n%s\nstderr:\n%s" % (rc, out, err)
    assert "Connection test: OK" in out