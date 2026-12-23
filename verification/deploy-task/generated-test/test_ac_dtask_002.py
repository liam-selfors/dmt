# hotdocs-criterion: sha256:866853cfd984c7aa65a2d27a1df27587617a8c32ccd102bc6de86e52b882d17c
import os

import pytest

import deploy_task


SECRET = "s3cr3t-Value-91"
DSN = "host=127.0.0.1 port=1 dbname=d password=" + SECRET


def write_project(project_dir, profile_output_lines):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    text = "shop:\n" + "  target: dev\n" + "  outputs:\n" + "    dev:\n"
    for line in profile_output_lines:
        text = text + "      " + line + "\n"
    (project_dir / "profiles.yml").write_text(text, encoding="utf-8")


def postgres_lines(with_dsn=False):
    lines = [
        "type: postgres",
        "host: 127.0.0.1",
        "port: 1",
        "user: u",
        "password: " + '"' + SECRET + '"',
        "dbname: d",
        "schema: public",
        "connect_retries: 0",
    ]
    if with_dsn:
        lines.append("dsn: " + '"' + DSN + '"')
    return lines


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)


def run_debug(project_dir, capsys):
    capsys.readouterr()
    rc = deploy_task.main(
        ["debug", "--project-dir", str(project_dir), "--log-format", "json"]
    )
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def test_debug_postgres_failure_masks_password(tmp_path, capsys):
    project_dir = (tmp_path / "pg").resolve()
    write_project(project_dir, postgres_lines())
    rc, out, err = run_debug(project_dir, capsys)
    assert rc == 4, (out, err)
    assert "Connection test: FAILED" in out
    assert "password: ***" in out
    assert "user: u" in out
    assert SECRET not in out
    assert SECRET not in err


def test_debug_postgres_dsn_is_masked(tmp_path, capsys):
    project_dir = (tmp_path / "pgdsn").resolve()
    write_project(project_dir, postgres_lines(with_dsn=True))
    rc, out, err = run_debug(project_dir, capsys)
    assert "dsn: ***" in out, (out, err)
    assert SECRET not in out
    assert SECRET not in err


def test_debug_duckdb_success_lines(tmp_path, capsys):
    project_dir = (tmp_path / "duck").resolve()
    write_project(
        project_dir,
        ["type: duckdb", "path: " + '"' + ":memory:" + '"', "schema: main"],
    )
    rc, out, err = run_debug(project_dir, capsys)
    assert rc == 0, (out, err)
    assert "Connection test: OK" in out
    lines = out.splitlines()
    assert len(lines) >= 7, out
    dir_forms = {str(project_dir), os.path.realpath(str(project_dir))}
    assert lines[1] == "project: shop"
    assert lines[2] in {"project directory: " + d for d in dir_forms}, lines[2]
    assert lines[3] in {"profiles directory: " + d for d in dir_forms}, lines[3]
    assert lines[4] == "profile: shop"
    assert lines[5] == "target: dev"
    assert lines[6] == "  type: duckdb"