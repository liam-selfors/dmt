# hotdocs-criterion: sha256:67aa5d2313f3c2cb5f6a6f2fe5b72b23ca5cc5522b7a405bb9a5bcac1492a874
"""AC-DTASK-002: `dmt debug` prints the project, profile and target, masks
secret credential values (including a DSN), and reports the connection test."""

import os

import deploy_task

SECRET = "s3cr3t-Value-91"
DSN = "postgresql://u:" + SECRET + "@127.0.0.1:1/d"


def _write_project(project_dir, output_lines):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    text = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
    )
    for key, value in output_lines:
        text = text + "      " + key + ": " + value + "\n"
    (project_dir / "profiles.yml").write_text(text, encoding="utf-8")


def _postgres_lines(with_dsn):
    lines = [
        ("type", "postgres"),
        ("host", repr("127.0.0.1")),
        ("port", repr(1)),
        ("user", repr("u")),
        ("password", repr(SECRET)),
        ("dbname", repr("d")),
        ("schema", repr("public")),
        ("connect_retries", repr(0)),
        ("connect_timeout", repr(2)),
    ]
    if with_dsn:
        lines.append(("dsn", repr(DSN)))
    return lines


def _isolate(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(str(tmp_path))


def _run(project_dir, capfd):
    capfd.readouterr()
    code = deploy_task.main(
        ["debug", "--project-dir", str(project_dir), "--log-format", "json"]
    )
    out, err = capfd.readouterr()
    return code, out, err


def test_debug_postgres_masks_password_and_fails_connection(tmp_path, monkeypatch, capfd):
    base = tmp_path.resolve()
    _isolate(monkeypatch, base)
    project_dir = base / "pg"
    _write_project(project_dir, _postgres_lines(False))

    code, out, err = _run(project_dir, capfd)

    assert code == 4
    assert "Connection test: FAILED" in out
    assert "password: ***" in out
    assert "user: u" in out
    assert SECRET not in out
    assert SECRET not in err


def test_debug_postgres_masks_dsn(tmp_path, monkeypatch, capfd):
    base = tmp_path.resolve()
    _isolate(monkeypatch, base)
    project_dir = base / "pgdsn"
    _write_project(project_dir, _postgres_lines(True))

    code, out, err = _run(project_dir, capfd)

    assert "dsn: ***" in out
    assert SECRET not in out
    assert SECRET not in err


def test_debug_duckdb_connects_and_prints_header_lines(tmp_path, monkeypatch, capfd):
    base = tmp_path.resolve()
    _isolate(monkeypatch, base)
    project_dir = base / "duck"
    _write_project(
        project_dir,
        [
            ("type", "duckdb"),
            ("path", repr(":memory:")),
            ("schema", repr("main")),
        ],
    )

    code, out, err = _run(project_dir, capfd)

    assert code == 0
    assert "Connection test: OK" in out
    lines = out.splitlines()
    expected = [
        "project: shop",
        "project directory: " + str(project_dir),
        "profiles directory: " + str(project_dir),
        "profile: shop",
        "target: dev",
        "  type: duckdb",
    ]
    assert lines[1:1 + len(expected)] == expected, out
    assert os.path.isabs(str(project_dir))