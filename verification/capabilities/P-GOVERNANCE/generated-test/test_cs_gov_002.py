# hotdocs-criterion: sha256:58ecb79f7cd9c69eb22f9a1ab9b6e350bcdcbfe83fafec32d9d07fb4965be8b8
"""CS-GOV-002: secrets never appear in `dmt debug --log-format json` output.

Given a postgres target whose password is "s3cr3t-Value-91"
When "dmt debug --log-format json" runs
Then no line of its output contains "s3cr3t-Value-91"
"""

import pytest

import compile_task  # noqa: F401  (component imports per the bundle)
import deploy_task
import dmt_cli  # noqa: F401
import dmt_logging
import model_linter  # noqa: F401


SECRET = "s3cr3t-Value-91"


def _write_project(project_dir, output_lines):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for line in output_lines:
        profiles += "      " + line + "\n"
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    description: A customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n",
        encoding="utf-8",
    )


def _run_debug(project_dir, capfd):
    dmt_logging.reset()
    try:
        code = deploy_task.main(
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
        captured = capfd.readouterr()
        dmt_logging.reset()
    return code, captured.out + captured.err


def _assert_no_secret(output):
    offending = [line for line in output.splitlines() if SECRET in line]
    assert offending == [], (
        "output lines contain the password: " + repr(offending)
    )


# An unreachable host (port 1 on localhost) makes the connection fail fast,
# so the connection-error path, which is the most likely to echo the DSN,
# is exercised without needing a live postgres server.
_DSN = (
    "postgresql://dmt_user:" + SECRET + "@127.0.0.1:1/shop?connect_timeout=2"
)


@pytest.mark.parametrize(
    "output_lines",
    [
        pytest.param(
            [
                "type: postgres",
                "dsn: " + repr(_DSN),
                "schema: main",
            ],
            id="password-in-dsn",
        ),
        pytest.param(
            [
                "type: postgres",
                "host: '127.0.0.1'",
                "port: 1",
                "user: dmt_user",
                "password: " + repr(SECRET),
                "dbname: shop",
                "schema: main",
            ],
            id="password-key",
        ),
    ],
)
def test_debug_json_output_never_contains_password(tmp_path, capfd, output_lines):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir, output_lines)

    code, output = _run_debug(project_dir, capfd)

    assert isinstance(code, int)
    _assert_no_secret(output)