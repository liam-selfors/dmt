# hotdocs-criterion: sha256:ac0f83fd866929eab08180916ab890f8efc9169a2b4c76546a4b7001a3b9e2c1
import importlib.util

import pytest

import conformance_task


def write_project(project_dir, profiles_text):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(profiles_text, encoding="utf-8")
    return project_dir


def no_conformance_line(out, err):
    for line in (out + "\n" + err).splitlines():
        if line.strip().startswith("Conformance:"):
            return False
    return "Conformance:" not in out and "Conformance:" not in err


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(tmp_path)


def test_unknown_target_returns_3_and_names_it(tmp_path, capsys):
    project = write_project(
        tmp_path / "shop",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(tmp_path / "dev.duckdb")) + "\n"
        "      schema: main\n",
    )
    capsys.readouterr()
    rc = conformance_task.main(
        [
            "conformance",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
            "--target",
            "nope",
        ]
    )
    out, err = capsys.readouterr()
    assert rc == 3
    assert "nope" in err
    assert no_conformance_line(out, err)


def test_unreachable_postgres_returns_4(tmp_path, capsys):
    if importlib.util.find_spec("psycopg") is None:
        pytest.skip("psycopg driver not installed")
    project = write_project(
        tmp_path / "shop_pg",
        "shop:\n"
        "  target: pg\n"
        "  outputs:\n"
        "    pg:\n"
        "      type: postgres\n"
        "      host: '127.0.0.1'\n"
        "      port: 1\n"
        "      user: dmt\n"
        "      password: dmt\n"
        "      dbname: dmt\n"
        "      schema: public\n"
        "      connect_timeout: 5\n",
    )
    capsys.readouterr()
    rc = conformance_task.main(
        [
            "conformance",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    out, err = capsys.readouterr()
    assert rc == 4
    assert err.strip() != ""
    assert no_conformance_line(out, err)