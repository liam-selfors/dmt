# hotdocs-criterion: sha256:e59b1931540b98ec804559397c425c16ec374abfe4c0bd706f77a18e0ffc3043
import os

import pytest

import conformance_task


def _write_minimal_project(project_dir, name):
    os.makedirs(project_dir, exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: " + name + "\n")
        fh.write("config-version: 1\n")


def _no_conformance_line(text):
    for line in text.splitlines():
        if line.strip().startswith("Conformance:"):
            return False
    return True


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)


def test_unknown_target_returns_3_and_names_it(tmp_path, capsys):
    project_dir = str(tmp_path / "shop")
    _write_minimal_project(project_dir, "shop")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(os.path.join(project_dir, "dev.duckdb")) + "\n"
            "      schema: main\n"
        )

    capsys.readouterr()
    rc = conformance_task.main(
        ["conformance", "--project-dir", project_dir, "--target", "nope"]
    )
    out, err = capsys.readouterr()

    assert rc == 3
    assert "nope" in err
    assert _no_conformance_line(out)
    assert _no_conformance_line(err)


def test_unreachable_postgres_returns_4(tmp_path, capsys):
    project_dir = str(tmp_path / "shop")
    _write_minimal_project(project_dir, "shop")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: postgres\n"
            "      host: '127.0.0.1'\n"
            "      port: 1\n"
            "      user: dmt\n"
            "      password: dmt\n"
            "      dbname: dmt\n"
            "      schema: public\n"
            "      connect_timeout: 5\n"
        )

    capsys.readouterr()
    rc = conformance_task.main(["conformance", "--project-dir", project_dir])
    out, err = capsys.readouterr()

    assert rc == 4
    assert err.strip() != ""
    assert _no_conformance_line(out)
    assert _no_conformance_line(err)