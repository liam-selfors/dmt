# hotdocs-criterion: sha256:6f2e9ab6f619bcf8bb42ccbc60d9219d7c0a9b669d423da224124e783fad2f82
import pytest

import conformance_task


def write_minimal_project(directory, name):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text(
        "name: " + name + "\n" + "config-version: 1\n"
    )


def write_profiles(directory, text):
    (directory / "profiles.yml").write_text(text)


def test_unknown_target_returns_3_and_names_target(tmp_path, capsys):
    project = tmp_path / "shop"
    write_minimal_project(project, "shop")
    write_profiles(
        project,
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: dev.duckdb\n"
        "      schema: main\n",
    )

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
    captured = capsys.readouterr()

    assert rc == 3
    assert "nope" in captured.err
    assert "Conformance:" not in captured.out
    assert "Conformance:" not in captured.err


def test_unreachable_postgres_returns_4(tmp_path, capsys):
    pytest.importorskip("psycopg")

    project = tmp_path / "shop"
    write_minimal_project(project, "shop")
    write_profiles(
        project,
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
        "      connect_timeout: 5\n",
    )

    rc = conformance_task.main(
        [
            "conformance",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    captured = capsys.readouterr()

    assert rc == 4
    assert captured.err.strip() != ""
    assert "Conformance:" not in captured.out
    assert "Conformance:" not in captured.err