# hotdocs-criterion: sha256:24efd3175b8252144655135d3a47f99dae8b21e1759a6b5a83a38e80d187b320
"""AC-DTASK-002: `dmt debug` prints the target with secrets masked, then tests the connection."""

import pytest

import deploy_task


SECRET = "s3cr3t-Value-91"


def _write_project(project_dir, profile_body):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(profile_body, encoding="utf-8")


def _postgres_profile():
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      host: " + repr("127.0.0.1") + "\n"
        "      port: 1\n"
        "      user: " + repr("u") + "\n"
        "      password: " + repr(SECRET) + "\n"
        "      dbname: " + repr("d") + "\n"
        "      schema: " + repr("public") + "\n"
        "      connect_retries: 0\n"
    )


def _duckdb_profile(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(db_path)) + "\n"
        "      schema: " + repr("main") + "\n"
        "      connect_retries: 0\n"
    )


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_debug_postgres_connection_failure_masks_secret(clean_env, capsys):
    project_dir = clean_env / "shop"
    _write_project(project_dir, _postgres_profile())

    rc = deploy_task.main(
        ["debug", "--project-dir", str(project_dir), "--log-format", "json"]
    )
    captured = capsys.readouterr()
    out, err = captured.out, captured.err

    assert rc == 4, "expected exit code 4, got %r\nstdout:\n%s\nstderr:\n%s" % (rc, out, err)
    assert "Connection test: FAILED" in out
    assert "password: ***" in out
    assert "user: u" in out
    assert SECRET not in out
    assert SECRET not in err


def test_debug_duckdb_connection_ok(clean_env, capsys):
    pytest.importorskip("duckdb")
    project_dir = clean_env / "shop"
    _write_project(project_dir, _duckdb_profile(clean_env / "dev.duckdb"))

    rc = deploy_task.main(
        ["debug", "--project-dir", str(project_dir), "--log-format", "json"]
    )
    captured = capsys.readouterr()
    out, err = captured.out, captured.err

    assert rc == 0, "expected exit code 0, got %r\nstdout:\n%s\nstderr:\n%s" % (rc, out, err)
    assert "Connection test: OK" in out