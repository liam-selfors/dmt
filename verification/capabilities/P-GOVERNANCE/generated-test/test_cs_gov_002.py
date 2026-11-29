# hotdocs-criterion: sha256:b41b9e6a1297ef3d18aa4946e690a4acf78db9fb3e09655beb7104a9376fa96f
import socket

import deploy_task
import dmt_logging


PASSWORD = "s3cr3t-Value-91"


def _free_closed_port():
    # A local port with nothing listening, so a connection attempt is refused fast.
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _write_project(project_dir, port):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n", encoding="utf-8"
    )
    (project_dir / "models").mkdir()
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      host: " + repr("127.0.0.1") + "\n"
        "      port: " + repr(port) + "\n"
        "      user: " + repr("dmt_user") + "\n"
        "      password: " + repr(PASSWORD) + "\n"
        "      dbname: " + repr("shop") + "\n"
        "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")


def test_cs_gov_002_debug_json_output_never_contains_password(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv("PGCONNECT_TIMEOUT", "2")
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write_project(project_dir, _free_closed_port())

    dmt_logging.reset()
    capsys.readouterr()
    try:
        exit_code = deploy_task.main(
            [
                "debug",
                "--log-format",
                "json",
                "--project-dir",
                str(project_dir),
                "--profiles-dir",
                str(project_dir),
            ]
        )
    finally:
        captured = capsys.readouterr()
        dmt_logging.reset()

    assert isinstance(exit_code, int)

    output = captured.out + "\n" + captured.err
    offending = [line for line in output.splitlines() if PASSWORD in line]
    assert offending == [], "password leaked in output lines: " + repr(offending)
    assert PASSWORD not in output