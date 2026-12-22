# hotdocs-criterion: sha256:81c8cff3d6d9d91af30b836adc784a280a4345ae0c7487df6e26d2ff7f115fcf
"""CS-GOV-002: `dmt debug --log-format json` never prints a target's password.

Given a postgres target whose password is "s3cr3t-Value-91"
When "dmt debug --log-format json" runs
Then no line of its output contains "s3cr3t-Value-91"

The password is carried in the target's `dsn`. The DSN points at a local
port nothing listens on, so `dmt debug` checks the configuration and
attempts the connection (which fails) without needing a live warehouse;
whatever it reports about the target or the failed connection must not
reveal the password.
"""

import compile_task  # noqa: F401  (component bundle import, as specified)
import deploy_task
import dmt_cli  # noqa: F401
import dmt_logging
import model_linter  # noqa: F401

SECRET = "s3cr3t-Value-91"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(project_dir):
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    dsn = (
        "postgresql://dmt_user:"
        + SECRET
        + "@127.0.0.1:1/dmt_db?connect_timeout=2"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + repr(dsn) + "\n"
        "      schema: " + repr("dmt_cs_gov_002") + "\n"
    )
    _write(project_dir / "profiles.yml", profiles)
    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    description: " + repr("A customer") + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
    )
    _write(project_dir / "models" / "customer.yml", model)


def test_cs_gov_002_debug_json_output_never_contains_password(tmp_path, capfd):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _make_project(project_dir)

    dmt_logging.reset()
    try:
        rc = deploy_task.main(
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
        captured = capfd.readouterr()
    finally:
        dmt_logging.reset()

    assert isinstance(rc, int)

    output = captured.out + captured.err
    offending = [line for line in output.splitlines() if SECRET in line]
    assert offending == [], (
        "dmt debug printed the target password on these lines: "
        + repr(offending)
    )