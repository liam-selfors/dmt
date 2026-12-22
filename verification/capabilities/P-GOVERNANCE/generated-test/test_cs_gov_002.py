# hotdocs-criterion: sha256:e09e7c6d8266f7de4ba5812d89cced31e125ac11914abdf907aff4b3f0e7f34e
"""CS-GOV-002: `dmt debug --log-format json` never prints a target's password.

Given a postgres target whose password is "s3cr3t-Value-91"
When "dmt debug --log-format json" runs
Then no line of its output contains "s3cr3t-Value-91"
"""

import json

import deploy_task
import dmt_logging


SECRET = "s3cr3t-Value-91"


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    # Port 1 on the loopback interface is closed, so the connection attempt
    # fails fast without needing a live warehouse; the password is still part
    # of the target configuration dmt reads and may report on.
    dsn = (
        "postgresql://dmt_user:"
        + SECRET
        + "@127.0.0.1:1/dmt_db?connect_timeout=2"
    )
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: "
        + json.dumps(dsn)
        + "\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    models = project_dir / "models"
    models.mkdir()
    (models / "customer.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    description: A customer of the shop\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: name\n"
        + "        type: string\n",
        encoding="utf-8",
    )


def test_cs_gov_002_debug_json_output_never_contains_password(
    tmp_path, capfd, monkeypatch
):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(tmp_path)

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write_project(project_dir)

    try:
        dmt_logging.reset()
    except Exception:
        pass

    argv = [
        "debug",
        "--log-format",
        "json",
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    try:
        code = deploy_task.main(argv)
    except SystemExit as exc:  # a CLI may exit instead of returning
        code = exc.code
    finally:
        try:
            dmt_logging.reset()
        except Exception:
            pass

    captured = capfd.readouterr()
    output = captured.out + captured.err

    # The command ran and produced a result (success, or a connection error
    # since nothing listens on the target port); it did not crash silently.
    assert code is None or isinstance(code, int)

    offending = [line for line in output.splitlines() if SECRET in line]
    assert offending == [], (
        "the target password appeared in dmt debug output: " + repr(offending)
    )
    assert SECRET not in output