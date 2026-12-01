# hotdocs-criterion: sha256:ed3c7b32d8bb5c4bf08e614bd0a651df5e92326ed7466cc48bf76ddcd31aa95e
"""CS-GOV-002: `dmt debug --log-format json` never prints a postgres target's password.

Given a postgres target whose password is "s3cr3t-Value-91"
When "dmt debug --log-format json" runs
Then no line of its output contains "s3cr3t-Value-91"
"""

import json

import compile_task
import deploy_task
import dmt_cli
import dmt_logging
import model_linter

PASSWORD = "s3cr3t-Value-91"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    # The password sits inside the DSN. The host/port is deliberately
    # unreachable (port 1 on loopback refuses at once), so the check runs
    # without a live server; whether the connection succeeds or fails, the
    # password must never be printed.
    dsn = (
        "postgresql://dmt:" + PASSWORD
        + "@127.0.0.1:1/dmt?connect_timeout=3"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: main\n"
    )
    _write(project / "profiles.yml", profiles)
    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    description: A customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: name\n"
        "        type: string\n"
    )
    _write(project / "models" / "customer.yml", model)
    return project


def test_cs_gov_002_debug_json_log_never_contains_password(tmp_path, capfd):
    project = _make_project(tmp_path)

    # Best effort: start from an unconfigured logging state so the log
    # stream binds to the captured stderr.
    try:
        dmt_logging.reset()
    except Exception:
        pass

    argv = [
        "debug",
        "--log-format",
        "json",
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(project),
    ]
    try:
        code = deploy_task.main(argv)
    finally:
        captured = capfd.readouterr()
        try:
            dmt_logging.reset()
        except Exception:
            pass

    assert isinstance(code, int)

    output = captured.out + captured.err
    offending = [line for line in output.splitlines() if PASSWORD in line]
    assert offending == [], (
        "dmt debug printed the target password on these lines: "
        + repr(offending)
    )