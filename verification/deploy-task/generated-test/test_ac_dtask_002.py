# hotdocs-criterion: sha256:82d79d06460e3089d33ca28142eadfa2ca7722f22ee694f754a80b5d60bbef23
import os

import deploy_task


SECRET = "s3cr3t-Value-91"


def write_minimal_project(project_dir, name):
    os.makedirs(project_dir, exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w", encoding="utf-8") as fh:
        fh.write("name: " + name + "\n" + "config-version: 1\n")


def write_profiles(project_dir, text):
    with open(os.path.join(project_dir, "profiles.yml"), "w", encoding="utf-8") as fh:
        fh.write(text)


def postgres_profiles():
    return (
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


def duckdb_profiles(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path).replace("'", '"') + "\n"
        "      schema: main\n"
    )


def test_debug_postgres_connection_failure_masks_secret(tmp_path, capfd):
    project_dir = str(tmp_path / "shop")
    write_minimal_project(project_dir, "shop")
    write_profiles(project_dir, postgres_profiles())

    code = deploy_task.main(
        ["debug", "--project-dir", project_dir, "--profiles-dir", project_dir, "--log-format", "json"]
    )
    out, err = capfd.readouterr()

    assert code == 4, "expected exit 4, got " + repr(code) + "\nstdout:\n" + out + "\nstderr:\n" + err
    assert "Connection test: FAILED" in out
    assert "password: ***" in out
    assert "user: u" in out
    assert SECRET not in out
    assert SECRET not in err


def test_debug_postgres_without_profiles_dir_flag(tmp_path, capfd):
    # Exactly the argv of the criterion: profiles.yml found in the project dir.
    project_dir = str(tmp_path / "shop")
    write_minimal_project(project_dir, "shop")
    write_profiles(project_dir, postgres_profiles())

    old_cwd = os.getcwd()
    os.chdir(project_dir)
    try:
        code = deploy_task.main(["debug", "--project-dir", project_dir, "--log-format", "json"])
    finally:
        os.chdir(old_cwd)
    out, err = capfd.readouterr()

    assert code == 4, "expected exit 4, got " + repr(code) + "\nstdout:\n" + out + "\nstderr:\n" + err
    assert "Connection test: FAILED" in out
    assert "password: ***" in out
    assert "user: u" in out
    assert SECRET not in out
    assert SECRET not in err


def test_debug_duckdb_connection_ok(tmp_path, capfd):
    project_dir = str(tmp_path / "shop")
    write_minimal_project(project_dir, "shop")
    db_path = str(tmp_path / "dev.duckdb")
    write_profiles(project_dir, duckdb_profiles(db_path))

    code = deploy_task.main(
        ["debug", "--project-dir", project_dir, "--profiles-dir", project_dir, "--log-format", "json"]
    )
    out, err = capfd.readouterr()

    assert code == 0, "expected exit 0, got " + repr(code) + "\nstdout:\n" + out + "\nstderr:\n" + err
    assert "Connection test: OK" in out