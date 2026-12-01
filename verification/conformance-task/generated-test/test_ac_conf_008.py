# hotdocs-criterion: sha256:b2bf21c8bd41580f0258a78b78ae3aa4c717e46b0b8224e6dd1d89b1568c2208
import importlib.util
import os

import pytest

import conformance_task


def _write_minimal_project(project_dir, profiles_text):
    os.makedirs(project_dir, exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w", encoding="utf-8") as fh:
        fh.write("name: shop\n" + "config-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w", encoding="utf-8") as fh:
        fh.write(profiles_text)


def _has_conformance_line(text):
    return any(line.startswith("Conformance:") for line in text.splitlines())


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)


def test_ac_conf_008_unknown_target_returns_3(tmp_path, capsys):
    project_dir = str(tmp_path / "shop")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(tmp_path / "dev.duckdb")) + "\n"
        "      schema: main\n"
    )
    _write_minimal_project(project_dir, profiles)
    capsys.readouterr()

    rc = conformance_task.main(
        ["conformance", "--project-dir", project_dir, "--target", "nope"]
    )
    captured = capsys.readouterr()

    assert rc == 3
    assert "nope" in captured.err
    assert not _has_conformance_line(captured.out)
    assert not _has_conformance_line(captured.err)


def test_ac_conf_008_unreachable_postgres_returns_4(tmp_path, capsys):
    if importlib.util.find_spec("psycopg") is None:
        pytest.skip("psycopg driver not installed")
    project_dir = str(tmp_path / "shop")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      host: 127.0.0.1\n"
        "      port: 1\n"
        "      user: dmt\n"
        "      password: dmt\n"
        "      dbname: dmt\n"
        "      schema: public\n"
        "      connect_timeout: 5\n"
    )
    _write_minimal_project(project_dir, profiles)
    capsys.readouterr()

    rc = conformance_task.main(["conformance", "--project-dir", project_dir])
    captured = capsys.readouterr()

    assert rc == 4
    assert captured.err.strip() != ""
    assert not _has_conformance_line(captured.out)
    assert not _has_conformance_line(captured.err)